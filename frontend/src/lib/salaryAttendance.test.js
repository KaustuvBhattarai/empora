import { describe, expect, it } from 'vitest';
import { canReopen, cutoffNote, pickRun, statusOf, TOTAL_COLUMNS } from './salaryAttendance';

describe('salary attendance', () => {
  it('names each state with a word', () => {
    expect(statusOf('locked').word).toBe('Locked');
    expect(statusOf('reopened').word).toBe('Re-opened');
    expect(statusOf('calculated').word).toBe('Calculated');
    expect(statusOf(undefined).word).toBe('—');
  });

  it('shows the totals RigoHR shows', () => {
    expect(TOTAL_COLUMNS.map(([, h]) => h).slice(0, 5)).toEqual(['P', 'Leave', 'ABS', 'UPL', 'DED']);
  });

  it('picks the asked run, else the newest regular one', () => {
    const runs = [
      { id: 'a', run_type: 'regular', status: 'locked', created_at: '2026-09-01' },
      { id: 'b', run_type: 'regular', status: 'computed', created_at: '2026-10-01' },
      { id: 'c', run_type: 'bonus', status: 'draft', created_at: '2026-11-01' },
      { id: 'd', run_type: 'regular', status: 'cancelled', created_at: '2026-11-02' },
    ];
    expect(pickRun(runs, 'a')).toBe('a');
    expect(pickRun(runs, 'zz')).toBe('b');
    expect(pickRun([], null)).toBeNull();
  });

  it('offers re-opening only before approval and once', () => {
    expect(canReopen({ status: 'computed' }, { status: 'locked' })).toBe(true);
    expect(canReopen({ status: 'approved' }, { status: 'locked' })).toBe(false);
    expect(canReopen({ status: 'locked' }, { status: 'locked' })).toBe(false);
    expect(canReopen({ status: 'computed' }, { status: 'reopened' })).toBe(false);
  });

  it('notes a cut-off before the period end', () => {
    expect(cutoffNote({ cutoff: '2026-09-10', endAd: '2026-09-16' })).toBe('2026-09-10');
    expect(cutoffNote({ cutoff: '2026-09-16', endAd: '2026-09-16' })).toBeNull();
  });
});
