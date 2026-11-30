import { describe, expect, it } from 'vitest';
import { assignmentBody, assignmentForm, assignmentReady, assignmentStatus } from './tempAssignments';

describe('acting and deputation', () => {
  it('needs the position for acting and a place for deputation', () => {
    const f = { ...assignmentForm(null, 'e1'), start: '2026-12-01', end: '2026-12-31' };
    expect(assignmentReady(f)).toBe(false);
    expect(assignmentReady({ ...f, designationId: 'd1' })).toBe(true);
    expect(assignmentReady({ ...f, designationId: 'd1', end: '2026-11-30' })).toBe(false);
    expect(assignmentReady({ ...f, kind: 'deputation', orgUnitId: 'u1' })).toBe(true);
  });

  it('sends the fields of its kind', () => {
    const f = {
      ...assignmentForm(null, 'e1'),
      start: '2026-12-01',
      end: '2026-12-31',
      kind: 'deputation',
      branchId: 'b1',
      commuteDays: 3,
      jobLevel: 'Officer',
      letterNo: ' HR/12 ',
      file: { id: 'f1', filename: 'letter.pdf' },
    };
    expect(assignmentBody(f)).toEqual({
      startDate: '2026-12-01',
      endDate: '2026-12-31',
      note: null,
      reason: null,
      letterNo: 'HR/12',
      fileId: 'f1',
      branchId: 'b1',
      orgUnitId: null,
      commuteDays: 3,
    });
  });

  it('words the status', () => {
    expect(assignmentStatus({ status: 'pending' })).toEqual({ tone: 'warning', label: 'Waiting' });
    expect(assignmentStatus({ status: 'active', end_request: { cancel: false } }).label).toBe('End waiting');
    expect(assignmentStatus({ status: 'declined' }).label).toBe('Declined');
  });
});
