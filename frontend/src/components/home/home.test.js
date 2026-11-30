import { describe, expect, it } from 'vitest';
import { bsMonthGrid } from '../../lib/bs';
import {
  dayGoal,
  dayTone,
  directionLabel,
  monthWeeks,
  parseBsMonth,
  PLAIN_DAY_MIN,
  shiftMinutes,
  sourceLabel,
  workedFromPunches,
} from './home';

const punch = (direction, hhmm, extra = {}) => ({ direction, punched_at: `2026-11-29T${hhmm}:00Z`, ...extra });

describe('the day goal on the home ring', () => {
  it('is the span of a day shift', () => {
    expect(shiftMinutes({ start: '10:00:00', end: '18:00:00', break_minutes: 0 })).toBe(480);
  });

  it('runs past midnight for a night shift', () => {
    expect(shiftMinutes({ start: '22:00:00', end: '06:00:00', break_minutes: 0, crosses_midnight: true })).toBe(480);
    expect(shiftMinutes({ start: '20:30', end: '04:45' })).toBe(495);
  });

  it('leaves out the fixed break, as worked time does', () => {
    expect(shiftMinutes({ start: '09:00:00', end: '18:00:00', break_minutes: 60 })).toBe(480);
    // A break as long as the shift is a mistake in the shift, not a day of nothing.
    expect(shiftMinutes({ start: '09:00', end: '10:00', break_minutes: 90 })).toBe(60);
  });

  it('is a plain eight-hour day without a shift', () => {
    expect(shiftMinutes(undefined)).toBeNull();
    expect(shiftMinutes({ start: null, end: '18:00' })).toBeNull();
    expect(dayGoal(undefined)).toEqual({ minutes: PLAIN_DAY_MIN, fromShift: false });
    expect(dayGoal({ start: '07:00', end: '13:00' })).toEqual({ minutes: 360, fromShift: true });
  });
});

describe('time worked today', () => {
  const now = Date.parse('2026-11-29T12:00:00Z');

  it('adds up the pairs and counts an open clock-in up to now', () => {
    expect(workedFromPunches([punch('in', '04:00'), punch('out', '06:00'), punch('in', '07:00')], now)).toBe(120 + 300);
  });

  it('skips superseded punches and a clock-out with no clock-in', () => {
    const list = [punch('out', '03:00'), punch('in', '04:00'), punch('in', '05:00', { superseded: true }), punch('out', '05:30')];
    expect(workedFromPunches(list, now)).toBe(90);
  });

  it('sorts the punches by time first', () => {
    expect(workedFromPunches([punch('out', '06:00'), punch('in', '04:00')], now)).toBe(120);
    expect(workedFromPunches([], now)).toBe(0);
  });

  it('says what each punch was in words', () => {
    expect(directionLabel('in')).toBe('Clocked in');
    expect(directionLabel('out')).toBe('Clocked out');
    expect(sourceLabel('device')).toBe('Terminal');
    expect(sourceLabel('something-new')).toBe('something-new');
  });
});

describe('the days of the month', () => {
  const today = '2026-11-29';
  const day = (status, extra = {}) => ({ local_date: '2026-11-20', status, late_min: 0, ...extra });

  it('draws each status in its tone', () => {
    expect(dayTone(day('Present'), today)).toBe('present');
    expect(dayTone(day('WFH'), today)).toBe('present');
    expect(dayTone(day('Travel'), today)).toBe('present');
    expect(dayTone(day('HalfDay'), today)).toBe('present');
    expect(dayTone(day('Present', { late_min: 12 }), today)).toBe('late');
    expect(dayTone(day('Incomplete', { first_in: 'x' }), today)).toBe('missing');
    expect(dayTone(day('Absent'), today)).toBe('absent');
    expect(dayTone(day('OnLeave'), today)).toBe('leave');
    expect(dayTone(day('HalfDayLeave'), today)).toBe('leave');
    for (const s of ['WeeklyOff', 'Holiday', 'OffShift', 'Unscheduled']) expect(dayTone(day(s), today)).toBe('off');
    expect(dayTone(day('SomethingNew'), today)).toBeNull();
    expect(dayTone(null, today)).toBeNull();
  });

  it('counts today as worked while the person is still clocked in', () => {
    const open = { local_date: today, status: 'Incomplete', first_in: '2026-11-29T04:10:00Z', last_out: null, late_min: 0 };
    expect(dayTone(open, today)).toBe('present');
    expect(dayTone({ ...open, late_min: 5 }, today)).toBe('late');
  });

  it('reads the month the dashboard reports', () => {
    expect(parseBsMonth('2083-08')).toEqual({ year: 2083, month: 8 });
    expect(parseBsMonth('2083-13')).toBeNull();
    expect(parseBsMonth(null)).toBeNull();
  });

  it('lays the month out in weeks with the other months left empty', () => {
    const weeks = monthWeeks(bsMonthGrid(2083, 8));
    for (const w of weeks) expect(w).toHaveLength(7);
    const days = weeks.flat().filter(Boolean);
    expect(days[0].bs.day).toBe(1);
    expect(days.every((c) => c.inMonth)).toBe(true);
    expect(days.at(-1).bs.day).toBe(days.length);
  });
});
