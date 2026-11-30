/**
 * Pure helpers for the employee home (pages/employee/HomePage.jsx and the parts in this folder): the day's goal for
 * the ring, the time worked so far, how a day of the month is drawn, and the words for a clock-in or clock-out.
 */

/** A plain working day, used when no shift is assigned: eight hours. */
export const PLAIN_DAY_MIN = 8 * 60;

const minutesOf = (hhmm) => {
  const m = /^(\d{1,2}):(\d{2})/.exec(hhmm ?? '');
  return m ? Number(m[1]) * 60 + Number(m[2]) : null;
};

/**
 * The work a shift asks for, in minutes: from its start to its end (past midnight for a night shift), less its fixed
 * break. The attendance engine counts worked time without the break, so this is what a full day of work adds up to.
 * Null when the shift or its times are missing.
 */
export function shiftMinutes(shift) {
  if (!shift) return null;
  const start = minutesOf(shift.start);
  const end = minutesOf(shift.end);
  if (start === null || end === null) return null;
  // An end at or before the start is the next morning: a night shift (crosses_midnight), or a full 24 hours.
  const span = end > start ? end - start : end - start + 1440;
  const net = span - (Number(shift.break_minutes) || 0);
  return net > 0 ? net : span;
}

/** The day's goal for the ring: the shift's work, or a plain eight-hour day when there is no shift. */
export function dayGoal(shift) {
  const minutes = shiftMinutes(shift);
  return minutes ? { minutes, fromShift: true } : { minutes: PLAIN_DAY_MIN, fromShift: false };
}

/** Minutes between paired clock-ins and clock-outs, counting an open clock-in up to `now`. */
export function workedFromPunches(punches, now) {
  let total = 0;
  let openAt = null;
  const live = punches.filter((p) => !p.superseded).sort((a, b) => Date.parse(a.punched_at) - Date.parse(b.punched_at));
  for (const p of live) {
    const ms = Date.parse(p.punched_at);
    if (p.direction === 'in' && openAt === null) openAt = ms;
    else if (p.direction === 'out' && openAt !== null) {
      total += ms - openAt;
      openAt = null;
    }
  }
  if (openAt !== null) total += Math.max(0, now - openAt);
  return Math.floor(total / 60_000);
}

export const directionLabel = (d) => (d === 'in' ? 'Clocked in' : d === 'out' ? 'Clocked out' : 'Recorded');
export const sourceLabel = (s) =>
  ({
    web: 'Web',
    mobile: 'Mobile',
    device: 'Terminal',
    manual: 'Added by HR',
    regularisation: 'Correction',
    moved: 'Moved by HR',
    kiosk: 'Kiosk',
    field: 'Field visit',
  })[s] ?? s;

/**
 * How a day of the month is drawn on the home calendar, from its attendance record:
 * 'present', 'late', 'missing' (a clock-in with no clock-out), 'absent', 'leave', 'off' (weekly off, holiday, no shift)
 * or null for a day with no record. Today's open day is present (or late) while the person is still at work, as the
 * status badge says.
 */
export function dayTone(day, todayIso) {
  if (!day) return null;
  const working = day.local_date === todayIso && day.status === 'Incomplete' && !!day.first_in && !day.last_out;
  switch (working ? 'Working' : day.status) {
    case 'Present':
    case 'WFH':
    case 'Travel':
    case 'HalfDay':
    case 'Working':
      return Number(day.late_min) > 0 ? 'late' : 'present';
    case 'Incomplete':
      return 'missing';
    case 'Absent':
      return 'absent';
    case 'OnLeave':
    case 'HalfDayLeave':
      return 'leave';
    case 'WeeklyOff':
    case 'Holiday':
    case 'OffShift':
    case 'Unscheduled':
      return 'off';
    default:
      return null;
  }
}

/** The legend of the home calendar, in the order it is read. `missing` is listed only in a month that has one. */
export const DAY_TONES = [
  { tone: 'present', label: 'Present' },
  { tone: 'late', label: 'Late' },
  { tone: 'missing', label: 'Missing punch' },
  { tone: 'absent', label: 'Absent' },
  { tone: 'leave', label: 'On leave' },
  { tone: 'off', label: 'Day off' },
];

/** "2083-08" (the BS month the dashboard reports) as { year, month }, or null. */
export function parseBsMonth(label) {
  const m = /^(\d{4})-(\d{2})$/.exec(label ?? '');
  if (!m) return null;
  const month = Number(m[2]);
  return month >= 1 && month <= 12 ? { year: Number(m[1]), month } : null;
}

/** Calendar cells in weeks of seven (Sunday first), with the days outside the month left empty (null). */
export function monthWeeks(cells) {
  const weeks = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7).map((c) => (c.inMonth ? c : null)));
  // A padded week of other months' days only (a month that starts on a Sunday) is dropped.
  return weeks.filter((w) => w.some(Boolean));
}
