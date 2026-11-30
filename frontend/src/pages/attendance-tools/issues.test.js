import { describe, expect, it } from 'vitest';
import { absentRows, approverCount, bulkMessage, pendingRows, progressText } from './issues';

const p = (instanceId, type, createdAt, step, totalSteps, who) => ({
  instanceId,
  type,
  createdAt,
  step,
  totalSteps,
  waitingOn: who.map((userId) => ({ userId, name: userId })),
});
const rows = [
  {
    employeeId: 'e1',
    empCode: 'E001',
    name: 'Sita',
    missing: [],
    absent: ['2026-10-05'],
    pending: [p('i2', 'time', '2026-10-07', 0, 2, ['u1'])],
  },
  {
    employeeId: 'e2',
    empCode: 'E002',
    name: 'Ram',
    missing: [],
    absent: [],
    pending: [p('i1', 'time', '2026-10-06', 1, 2, ['u1', 'u2']), p('i3', 'leave', '2026-10-08', 0, 1, ['u3'])],
  },
];

describe('attendance issues', () => {
  it('splits the rows into RigoHR tabs', () => {
    expect(absentRows(rows).map((r) => r.empCode)).toEqual(['E001']);
    expect(pendingRows(rows, 'time').map((x) => [x.instanceId, x.name])).toEqual([
      ['i1', 'Ram'],
      ['i2', 'Sita'],
    ]);
    expect(pendingRows(rows, 'leave').map((x) => x.instanceId)).toEqual(['i3']);
  });

  it('shows the step as Approvals does and counts approvers once', () => {
    expect(progressText(rows[1].pending[0])).toBe('Step 2 of 2');
    expect(progressText({ step: 0, totalSteps: 0 })).toBe('—');
    expect(approverCount(pendingRows(rows, 'time'))).toBe(2);
  });

  it('says what Notify All did', () => {
    expect(bulkMessage({ sent: 2, alreadyToday: 1, noSignIn: 0, emails: 1 })).toBe(
      'Sent to 2 people, 1 also by e-mail. 1 person was already reminded today.',
    );
    expect(bulkMessage({ sent: 0, alreadyToday: 0, noSignIn: 3, emails: 0 })).toBe('Nothing sent. 3 people have no sign-in to notify.');
  });
});
