/**
 * A weekly off rule that can mark a weekday as a half day off (LV-15), as Rigo's Weekly Off Days allows: each weekday
 * is a working day, a full day off, or a half day off in its first or its second half. The server holds the full days as
 * `days` (0 = Sunday ... 6 = Saturday) and the half days as `halfDays` ({'6': 'first'}); a weekday is never in both.
 */
import { WEEKDAYS } from './weeklyOffCsv';

export const DAY_STATES = [
  { value: 'work', label: 'Working day' },
  { value: 'off', label: 'Day off' },
  { value: 'first', label: 'Half day off: first half' },
  { value: 'second', label: 'Half day off: second half' },
];

/** What one weekday is in a rule. */
export function dayState(days, halfDays, weekday) {
  if ((days ?? []).includes(weekday)) return 'off';
  const h = (halfDays ?? {})[String(weekday)];
  return h === 'first' || h === 'second' ? h : 'work';
}

/** The rule with one weekday set to a state: {days (sorted), halfDays}. */
export function setDayState(days, halfDays, weekday, state) {
  const off = new Set(days ?? []);
  const half = { ...(halfDays ?? {}) };
  off.delete(weekday);
  delete half[String(weekday)];
  if (state === 'off') off.add(weekday);
  else if (state === 'first' || state === 'second') half[String(weekday)] = state;
  return { days: [...off].sort((a, b) => a - b), halfDays: half };
}

/** "Friday, Saturday (first half)": the days off in words, full days first. */
export function dayNamesWithHalves(days, halfDays) {
  const names = (days ?? []).map((d) => WEEKDAYS[d]);
  const halves = Object.entries(halfDays ?? {})
    .map(([d, h]) => [Number(d), h])
    .filter(([, h]) => h === 'first' || h === 'second')
    .sort((a, b) => a[0] - b[0])
    .map(([d, h]) => `${WEEKDAYS[d]} (${h} half)`);
  const all = [...names, ...halves];
  return all.length ? all.join(', ') : 'None';
}

/** Whether a rule has any day off at all, full or half (a rule with none is sent as it is: no weekly off). */
export function hasHalfDay(halfDays) {
  return Object.values(halfDays ?? {}).some((h) => h === 'first' || h === 'second');
}
