import { onTravel } from './travel';

/**
 * Who's in: the rules behind each view of a day (RigoHR's Daily Attendance tabs) and the names of where a punch came
 * from. One rule per view, used for both the count and the rows shown, so the two always agree.
 */

const OFF_DAYS = new Set(['Holiday', 'WeeklyOff', 'OnLeave']);
const flagged = (r, kind) => (r.flags ?? []).some((f) => f.kind === kind);

export const onLeave = (r) => r.status === 'OnLeave' || r.status === 'HalfDayLeave';
export const notYetIn = (r) => !r.first_in && !OFF_DAYS.has(r.status) && !onTravel(r);

/** A punch is missing once the day is over: an unpaired punch, or a clock-in with no clock-out on a past day. A day
 * still open (first and last scan, window not closed) has no clock-out yet by design: the last scan becomes it. */
export const missingPunch = (r, { isToday = false } = {}) =>
  !flagged(r, 'DayOpen') &&
  (r.status === 'Incomplete' || flagged(r, 'UnpairedPunch') || (!isToday && flagged(r, 'MissingOut')));

/** The views of a day, in RigoHR's order. `key` is the `filter` in the page address; the first seven keep the keys
 * dashboards and insights already link to. */
export function dayViews({ isToday = false } = {}) {
  return [
    { key: 'in', label: 'Present', match: (r) => !!r.first_in },
    { key: 'absent', label: 'Absent', match: (r) => r.status === 'Absent' },
    { key: 'missing', label: 'Missing punch', match: (r) => missingPunch(r, { isToday }) },
    { key: 'notyet', label: isToday ? 'Not yet in' : 'No punch', match: notYetIn },
    { key: 'leave', label: 'Leave', match: onLeave },
    { key: 'travel', label: 'Travel', match: onTravel },
    { key: 'late', label: 'Late in', match: (r) => (r.late_min ?? 0) > 0 },
    { key: 'early_in', label: 'Early in', match: (r) => (r.early_in_min ?? 0) > 0 },
    { key: 'late_out', label: 'Late out', match: (r) => (r.late_out_min ?? 0) > 0 },
    { key: 'early_out', label: 'Early out', match: (r) => (r.early_min ?? 0) > 0 },
    { key: 'remote', label: 'From home', match: (r) => !!r.remote },
    { key: 'on_site', label: 'On site', match: (r) => !!r.on_site },
    { key: 'off_site', label: 'Off site', match: (r) => !!r.off_site },
  ];
}

/** Counts per view and the rows of the chosen one (`all` for everyone). */
export function applyView(rows, key, opts) {
  const views = dayViews(opts);
  const counts = Object.fromEntries(views.map((v) => [v.key, rows.filter(v.match).length]));
  const view = views.find((v) => v.key === key);
  return { counts, rows: view ? rows.filter(view.match) : rows, key: view ? key : 'all' };
}

/** RigoHR's attendance sources ("mode"), as the server groups them. */
export const SOURCE_OPTIONS = [
  { value: 'device', label: 'Device' },
  { value: 'web', label: 'Web' },
  { value: 'mobile', label: 'Mobile' },
  { value: 'kiosk', label: 'Kiosk' },
  { value: 'field', label: 'Out attendance' },
  { value: 'time_request', label: 'Time request' },
];
const SOURCE_LABEL = Object.fromEntries(SOURCE_OPTIONS.map((o) => [o.value, o.label]));
export const sourceName = (group) => (group ? (SOURCE_LABEL[group] ?? group) : '');

/** RigoHR's day type. */
export const dayTypeName = (t) => ({ working: 'Working day', weekly_off: 'Weekly off', holiday: 'Holiday' })[t] ?? '';

/** What became of a punch, for the day's list: removed (a removal row), replaced by a correction, or counted. */
export function punchState(p) {
  if (p.removed) return { word: 'Removal', tone: 'neutral' };
  if (p.superseded) return { word: 'Replaced', tone: 'neutral' };
  return { word: 'Counted', tone: 'success' };
}

/** Punches whose removal can be asked for: counted ones (not already replaced or removed, and not a removal). */
export const removable = (p) => !p.removed && !p.superseded;
