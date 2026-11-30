import { describe, expect, it } from 'vitest';
import { absenceState, currentReplacements, delegationState, replacementForm, replacementReady } from './approverAbsence';

describe('approver absences', () => {
  it('names the states', () => {
    expect(absenceState('confirmed')).toEqual({ label: 'Confirmed', tone: 'success' });
    expect(absenceState('potential').label).toBe('Potential');
    expect(delegationState('cancelled').label).toBe('Ended early');
  });

  it('keeps the replacements still running or to come', () => {
    const rows = [
      { id: 'a', from_date: '2026-12-05', to_date: '2026-12-09', cancelled_at: null },
      { id: 'b', from_date: '2026-11-01', to_date: '2026-11-20', cancelled_at: null },
      { id: 'c', from_date: '2026-11-28', to_date: '2026-12-02', cancelled_at: null },
    ];
    expect(currentReplacements(rows, '2026-11-30').map((r) => r.id)).toEqual(['c', 'a']);
  });

  it('fills the form from an absence and checks it', () => {
    const f = replacementForm({ userId: 'u1', from: '2026-12-01', to: '2026-12-03', leaveType: 'Home leave' });
    expect(f).toEqual({ userId: 'u1', delegateId: null, from: '2026-12-01', to: '2026-12-03', note: 'Home leave' });
    expect(replacementReady(f)).toBe(false);
    expect(replacementReady({ ...f, delegateId: 'u2' })).toBe(true);
    expect(replacementReady({ ...f, delegateId: 'u1' })).toBe(false);
    expect(replacementReady({ ...f, delegateId: 'u2', to: '2026-11-30' })).toBe(false);
  });
});
