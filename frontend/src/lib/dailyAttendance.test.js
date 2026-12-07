import { describe, expect, it } from 'vitest';
import { applyView, dayTypeName, dayViews, missingPunch, notYetIn, punchState, removable, sourceName } from './dailyAttendance';

const rows = [
  { emp: 'a', status: 'Present', first_in: '2026-09-21T04:00:00Z', late_min: 5, early_in_min: 0, late_out_min: 30, on_site: true },
  { emp: 'b', status: 'Absent', first_in: null },
  { emp: 'c', status: 'Incomplete', first_in: '2026-09-21T04:10:00Z', early_in_min: 20, off_site: true },
  { emp: 'd', status: 'OnLeave', first_in: null },
  { emp: 'e', status: 'Present', first_in: '2026-09-21T04:00:00Z', flags: [{ kind: 'Travel' }], early_min: 12 },
  { emp: 'f', status: null, first_in: null },
];
const emps = (r) => r.map((x) => x.emp);

describe('day views', () => {
  it('count and rows agree for every view', () => {
    for (const v of dayViews()) {
      const { counts, rows: shown } = applyView(rows, v.key);
      expect(counts[v.key]).toBe(shown.length);
    }
  });

  it('match RigoHR tabs', () => {
    const pick = (k) => emps(applyView(rows, k).rows);
    expect(pick('in')).toEqual(['a', 'c', 'e']);
    expect(pick('absent')).toEqual(['b']);
    expect(pick('missing')).toEqual(['c']);
    expect(pick('leave')).toEqual(['d']);
    expect(pick('travel')).toEqual(['e']);
    expect(pick('late')).toEqual(['a']);
    expect(pick('early_in')).toEqual(['c']);
    expect(pick('late_out')).toEqual(['a']);
    expect(pick('early_out')).toEqual(['e']);
    expect(pick('on_site')).toEqual(['a']);
    expect(pick('off_site')).toEqual(['c']);
    expect(pick('notyet')).toEqual(['b', 'f']);
  });

  it('falls back to everyone for an unknown view', () => {
    const r = applyView(rows, 'nope');
    expect(r.key).toBe('all');
    expect(r.rows).toHaveLength(rows.length);
  });

  it('keeps the keys older links use', () => {
    const keys = dayViews().map((v) => v.key);
    for (const k of ['in', 'late', 'absent', 'notyet', 'leave', 'travel', 'remote']) expect(keys).toContain(k);
  });

  it('a clock-in without a clock-out is missing only once the day is over', () => {
    const open = { status: 'Present', first_in: 'x', flags: [{ kind: 'MissingOut' }] };
    expect(missingPunch(open, { isToday: true })).toBe(false);
    expect(missingPunch(open, { isToday: false })).toBe(true);
    expect(dayViews({ isToday: true }).find((v) => v.key === 'notyet').label).toBe('Not yet in');
  });

  it('a day still open (first and last scan) is not a missing punch, even from yesterday', () => {
    const open = { status: 'Incomplete', first_in: 'x', flags: [{ kind: 'DayOpen', untilMs: 1 }] };
    expect(missingPunch(open, { isToday: true })).toBe(false);
    expect(missingPunch(open, { isToday: false })).toBe(false);
    expect(missingPunch({ status: 'Incomplete', first_in: 'x', flags: [] }, { isToday: false })).toBe(true);
  });

  it('a traveller or someone on leave is not "not yet in"', () => {
    expect(notYetIn({ status: 'Travel' })).toBe(false);
    expect(notYetIn({ status: 'OnLeave' })).toBe(false);
    expect(notYetIn({ status: 'Absent' })).toBe(true);
  });
});

describe('names and punch states', () => {
  it('names sources and day types', () => {
    expect(sourceName('time_request')).toBe('Time request');
    expect(sourceName('field')).toBe('Out attendance');
    expect(sourceName(null)).toBe('');
    expect(dayTypeName('weekly_off')).toBe('Weekly off');
    expect(dayTypeName(null)).toBe('');
  });

  it('marks replaced punches and removals', () => {
    expect(punchState({ superseded: true }).word).toBe('Replaced');
    expect(punchState({ removed: true }).word).toBe('Removal');
    expect(punchState({}).word).toBe('Counted');
    expect(removable({ superseded: true })).toBe(false);
    expect(removable({ removed: true })).toBe(false);
    expect(removable({})).toBe(true);
  });
});
