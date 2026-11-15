import { describe, expect, it, vi } from 'vitest';
import { approveInBatches, BULK_LIMIT, HR_ACTION_LABEL, humanize, inBulk, isHrAction, summaryFields } from './approvals';

const ids = (n) => Array.from({ length: n }, (_, i) => `id-${i}`);
const allOk = async (batch) => ({ results: batch.map((id) => ({ id, state: 'approved' })) });

describe('approveInBatches', () => {
  it('sends more than 200 requests in batches the API accepts, in order', async () => {
    const send = vi.fn(allOk);
    const progress = vi.fn();
    const r = await approveInBatches(ids(450), send, { onProgress: progress });
    expect(send.mock.calls.map(([b]) => b.length)).toEqual([BULK_LIMIT, BULK_LIMIT, 50]);
    expect(r.approved).toHaveLength(450);
    expect(r.failed).toEqual([]);
    expect(r.notTried).toEqual([]);
    expect(progress.mock.calls.at(-1)).toEqual([450, 450]);
  });

  it('reports each refused request with the reason', async () => {
    const send = async (batch) => ({
      results: batch.map((id) => (id === 'id-3' ? { id, error: 'already decided' } : { id, state: 'approved' })),
    });
    const r = await approveInBatches(ids(5), send);
    expect(r.approved).toHaveLength(4);
    expect(r.failed).toEqual([{ id: 'id-3', error: 'already decided' }]);
  });

  it('stops at a failed batch and lists what was not tried', async () => {
    let call = 0;
    const send = async (batch) => {
      call += 1;
      if (call === 2) throw new Error('network down');
      return allOk(batch);
    };
    const r = await approveInBatches(ids(450), send);
    expect(r.approved).toHaveLength(200);
    expect(r.notTried).toHaveLength(250);
    expect(r.error.message).toBe('network down');
  });

  it('never counts a request the server did not answer for as approved', async () => {
    const send = async (batch) => ({ results: batch.slice(1).map((id) => ({ id, state: 'approved' })) });
    const r = await approveInBatches(ids(3), send);
    expect(r.approved).toEqual(['id-1', 'id-2']);
    expect(r.failed).toEqual([{ id: 'id-0', error: 'no answer from the server' }]);
  });
});

describe('summaryFields', () => {
  it('shows plain fields in words and never ids or nested objects', () => {
    const f = summaryFields(
      { employeeId: '0190-x', reviewId: 3, recommendation: 'confirm', lastWorkingDay: '2026-04-30', extended: false, x: { a: 1 } },
      { fmtDate: (d) => `BS(${d})` },
    );
    expect(f).toEqual([
      ['Recommendation', 'confirm'],
      ['Last working day', 'BS(2026-04-30)'],
      ['Extended', 'No'],
    ]);
  });

  it('drops values that are uuids whatever their key', () => {
    expect(summaryFields({ subject: '01a1dff4-02ef-7f70-90e7-fb53caf878ea', title: 'Driver' })).toEqual([['Title', 'Driver']]);
  });

  it('humanizes camel and snake case keys', () => {
    expect(humanize('salaryMin')).toBe('Salary min');
    expect(humanize('reason_category')).toBe('Reason category');
  });
});

describe('inBulk', () => {
  it('leaves out terminal commands and steps decided for someone else', () => {
    expect(inBulk({ objectType: 'leave_request' })).toBe(true);
    expect(inBulk({ objectType: 'device_command_request' })).toBe(false);
    expect(inBulk({ objectType: 'leave_request', override: true, stepLabel: 'Line manager' })).toBe(false);
  });
});

describe('HR actions waiting for a second HR user', () => {
  it('has a label per kind and keeps exits and disciplinary decisions out of "Approve all"', () => {
    expect(isHrAction('termination')).toBe(true);
    expect(isHrAction('profile_change')).toBe(false);
    expect(HR_ACTION_LABEL.calibration_override).toBe('Calibration override');
    for (const t of ['separation', 'termination', 'disciplinary_decision']) expect(inBulk({ objectType: t })).toBe(false);
    expect(inBulk({ objectType: 'promotion' })).toBe(true);
    expect(inBulk({ objectType: 'promotion', override: true })).toBe(false);
  });
});
