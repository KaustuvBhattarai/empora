import { adToBs, bsMonthBounds, BS_MONTH_NAMES_EN } from '@/lib/bs-calendar';

/**
 * The figures and the career story of a person's page (EmployeeDetailPage, My profile), worked out from what the
 * records hold: the employee record, their career events, their assignment history, their leave balances and their
 * attendance days. Nothing here invents an event: a step is shown only when a record says it happened or is planned.
 */

const DAY_MS = 86_400_000;
const ISO = /^\d{4}-\d{2}-\d{2}/;

function iso(v) {
  return typeof v === 'string' && ISO.test(v) ? v.slice(0, 10) : null;
}

function num(v) {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
}

function bsOrNull(ad) {
  try {
    return adToBs(ad);
  } catch {
    return null;
  }
}

function adParts(ad) {
  return { year: Number(ad.slice(0, 4)), month: Number(ad.slice(5, 7)), day: Number(ad.slice(8, 10)) };
}

/**
 * Whole years and months from one date to another (yyyy-mm-dd), and the days between them. Counted in the Nepali
 * calendar when both dates are in its table, so someone who joined on 2 Baishakh is a year longer in post on
 * 2 Baishakh; otherwise in the Gregorian one. Null when a date is missing or `to` is before `from`.
 */
export function tenure(fromAd, toAd) {
  const from = iso(fromAd);
  const to = iso(toAd);
  if (!from || !to || to < from) return null;
  const bsFrom = bsOrNull(from);
  const bsTo = bsOrNull(to);
  const [a, b] = bsFrom && bsTo ? [bsFrom, bsTo] : [adParts(from), adParts(to)];
  const months = Math.max(0, (b.year - a.year) * 12 + (b.month - a.month) - (b.day < a.day ? 1 : 0));
  const days = Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / DAY_MS);
  return { years: Math.floor(months / 12), months: months % 12, days };
}

const unit = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;

/** The record's service period ({ years, months, days } from the server, CH-5) in words: "7 years 10 months 10 days". */
export function servicePeriodText(p) {
  if (!p) return null;
  const parts = [p.years ? unit(p.years, 'year') : null, p.months ? unit(p.months, 'month') : null, p.days ? unit(p.days, 'day') : null];
  return parts.filter(Boolean).join(' ') || 'Joined today';
}

/**
 * A tenure as figures and units, for a figure drawn large with its units small: [{ value: 3, unit: 'years' },
 * { value: 2, unit: 'months' }], or days under a month. Empty for no tenure.
 */
export function tenureParts(t) {
  if (!t) return [];
  if (t.years === 0 && t.months === 0) return [{ value: t.days, unit: t.days === 1 ? 'day' : 'days' }];
  const parts = [];
  if (t.years > 0) parts.push({ value: t.years, unit: t.years === 1 ? 'year' : 'years' });
  if (t.months > 0) parts.push({ value: t.months, unit: t.months === 1 ? 'month' : 'months' });
  return parts;
}

/** "3 years 2 months", "1 year", "11 months", "12 days"; null for no tenure. */
export function tenureWords(t) {
  if (!t) return null;
  if (t.years === 0 && t.months === 0) return unit(t.days, 'day');
  return [t.years ? unit(t.years, 'year') : null, t.months ? unit(t.months, 'month') : null].filter(Boolean).join(' ');
}

/**
 * Where a person stands in time: joined (or joins), left (or leaves), and the tenure up to today or to the exit
 * date. `phase` is 'future' before the join date, 'left' after the exit date, otherwise 'serving'.
 */
export function serviceSpan(employee, today) {
  const joined = iso(employee?.join_date);
  const exit = iso(employee?.exit_date);
  if (!joined) return { joined: null, exit, phase: 'serving', tenure: null };
  if (joined > today) return { joined, exit, phase: 'future', tenure: null };
  const left = (exit && exit < today) || employee?.status === 'exited';
  const until = left && exit ? exit : today;
  return { joined, exit, phase: left ? 'left' : 'serving', tenure: tenure(joined, until < joined ? joined : until) };
}

/** The year a date falls in, in the Nepali calendar when it can be (the year the page's dates are written in). */
export function yearOf(ad) {
  const d = iso(ad);
  if (!d) return '';
  const bs = bsOrNull(d);
  return String(bs ? bs.year : d.slice(0, 4));
}

const EMPLOYMENT = { regular: 'regular', work_based: 'work-based', time_based: 'time-based', casual: 'casual', part_time: 'part-time' };

/** What changed from one assignment period to the next, as a career step; null when nothing a person would see did. */
function placementStep(prev, cur) {
  const parts = [];
  const branch = (prev.branch_id ?? null) !== (cur.branch_id ?? null);
  const unit = (prev.org_unit_id ?? null) !== (cur.org_unit_id ?? null);
  const manager = (prev.manager_id ?? null) !== (cur.manager_id ?? null);
  const type = (prev.employment_type ?? null) !== (cur.employment_type ?? null) && !!cur.employment_type;
  if (branch) parts.push(cur.branch_name ? `${cur.branch_name} branch` : 'no branch');
  if (unit) parts.push(cur.org_unit_name ?? 'no department');
  if (manager) parts.push(`reports to ${cur.manager_name ?? 'nobody'}`);
  if (type) parts.push(EMPLOYMENT[cur.employment_type] ?? String(cur.employment_type).replace(/_/g, '-'));
  if (!parts.length) return null;
  const label =
    branch || unit
      ? 'Transferred'
      : manager && !type
        ? 'Manager changed'
        : type && !manager
          ? 'Employment type changed'
          : 'Assignment changed';
  const summary = parts.join(', ');
  return { label, summary: summary.charAt(0).toUpperCase() + summary.slice(1) };
}

// Within one day: what ends a career first, what starts it last, so a day reads top to bottom as newest first.
const DAY_RANK = { separation: 0, hire: 2, rehire: 2 };
const STATE_RANK = { upcoming: 0, scheduled: 0, done: 1 };

/**
 * The career as steps, newest first: { key, kind, label, date, state ('done' | 'scheduled' | 'upcoming'), summary,
 * reason, note, by, eventId, current }.
 *
 * - Career events, as recorded (a scheduled one is 'scheduled' until its day).
 * - The join date, when no hire event was recorded (people added before the career history existed).
 * - The probation end, when no confirmation was recorded: 'upcoming' while it is ahead.
 * - The exit date, when no separation was recorded yet (an exit under way in the lifecycle module sets it first).
 * - A change between two periods of the assignment history on a day with no career event (older records, from before
 *   changes were made as career events).
 *
 * `current` marks the newest step that has happened.
 */
export function buildCareer({ events, assignments, employee, today }) {
  const evs = Array.isArray(events) ? events : [];
  const has = (kind) => evs.some((e) => e.kind === kind);
  const steps = evs.map((e, i) => ({
    key: `event-${e.id ?? i}`,
    kind: e.kind,
    label: e.label ?? e.kind,
    date: iso(e.effectiveDate),
    state: e.status === 'scheduled' ? 'scheduled' : 'done',
    summary: e.summary || null,
    reason: e.reason || null,
    note: e.note || null,
    by: e.createdBy || null,
    eventId: e.id ?? null,
  }));
  const eventDays = new Set(steps.map((s) => s.date));
  const joined = iso(employee?.join_date);
  if (joined && !has('hire') && !steps.some((s) => s.kind === 'rehire' && s.date === joined)) {
    const ahead = joined > today;
    steps.push({ key: 'joined', kind: 'hire', label: ahead ? 'Joins' : 'Joined', date: joined, state: ahead ? 'upcoming' : 'done' });
  }
  const probation = iso(employee?.probation_end);
  if (probation && !has('confirmation') && (!joined || probation >= joined)) {
    const ahead = probation >= today;
    steps.push({
      key: 'probation',
      kind: 'probation_end',
      label: ahead ? 'Probation ends' : 'Probation ended',
      date: probation,
      state: ahead ? 'upcoming' : 'done',
    });
  }
  const exit = iso(employee?.exit_date);
  if (exit && !has('separation')) {
    const ahead = exit >= today;
    steps.push({
      key: 'exit',
      kind: 'separation',
      label: ahead ? 'Last working day' : 'Left the company',
      date: exit,
      state: ahead ? 'upcoming' : 'done',
    });
  }
  const periods = (Array.isArray(assignments) ? assignments : [])
    .filter((p) => iso(p.valid_from))
    .sort((a, b) => (a.valid_from < b.valid_from ? -1 : a.valid_from > b.valid_from ? 1 : 0));
  for (let i = 1; i < periods.length; i += 1) {
    const day = iso(periods[i].valid_from);
    // The first period is where the record starts, not a change; a day with a career event already tells its story.
    if (!day || eventDays.has(day) || (joined && day <= joined) || day > today) continue;
    const step = placementStep(periods[i - 1], periods[i]);
    if (step) steps.push({ key: `placement-${day}`, kind: 'placement', ...step, date: day, state: 'done' });
  }

  const dated = steps.filter((s) => s.date);
  const order = dated.map((s, i) => ({ s, i }));
  order.sort((x, y) => {
    if (x.s.date !== y.s.date) return x.s.date < y.s.date ? 1 : -1;
    const st = STATE_RANK[x.s.state] - STATE_RANK[y.s.state];
    if (st) return st;
    const rank = (DAY_RANK[x.s.kind] ?? 1) - (DAY_RANK[y.s.kind] ?? 1);
    return rank || x.i - y.i;
  });
  const out = order.map(({ s }) => ({ summary: null, reason: null, note: null, by: null, eventId: null, ...s, current: false }));
  const now = out.find((s) => s.state === 'done');
  if (now) now.current = true;
  return out;
}

/** Steps grouped by year, in order: [{ year: '2083', steps }]. */
export function groupByYear(steps) {
  const groups = [];
  for (const s of steps ?? []) {
    const year = yearOf(s.date);
    const last = groups[groups.length - 1];
    if (last && last.year === year) last.steps.push(s);
    else groups.push({ year, steps: [s] });
  }
  return groups;
}

/**
 * A leave balance as a ring: what is available, what is waiting for approval, and `whole`, what was credited this
 * fiscal year (opening, accrual, carry-forward, comp-off, adjustments) when the balance can be read against it.
 * A leave granted per event (maternity, mourning) has no credits: its balance is "up to N days per event", so `whole`
 * is null and the ring shows no fraction. `perEvent` says which.
 */
export function ringOf(b) {
  const available = Math.max(0, num(b?.available));
  const pending = Math.max(0, num(b?.pending));
  const credited = num(b?.opening) + num(b?.accrued) + num(b?.carried) + num(b?.compOff) + num(b?.adjustments);
  const whole = credited > 0 && available + pending <= credited + 0.001 ? credited : null;
  return {
    available,
    pending,
    whole,
    perEvent: /per event/i.test(String(b?.explanation ?? '')),
    taken: Math.max(0, num(b?.taken) - num(b?.cancelled)),
  };
}

/**
 * The balances worth a ring on an overview: every paid leave, and an unpaid one only when something was taken,
 * is waiting or is available (an unused "leave without pay" at 0.0 says nothing).
 */
export function ringWorthy(balances) {
  return (balances ?? []).filter((b) => b.paid !== false || num(b.available) > 0 || num(b.taken) > 0 || num(b.pending) > 0);
}

/** Days of leave taken this fiscal year, net of cancellations, and the fiscal year's label. */
export function leaveTaken(balances) {
  const rows = balances ?? [];
  const days = rows.reduce((n, b) => n + Math.max(0, num(b.taken) - num(b.cancelled)), 0);
  return { days: Math.round(days * 100) / 100, fiscalYear: rows.find((b) => b.fiscalYear)?.fiscalYear ?? null };
}

/** The Nepali month a date falls in: its first and last days (AD) and its name; null outside the calendar's table. */
export function monthOf(ad) {
  const d = iso(ad);
  const bs = d ? bsOrNull(d) : null;
  if (!bs) return null;
  try {
    return { ...bsMonthBounds(bs.year, bs.month), name: BS_MONTH_NAMES_EN[bs.month - 1], year: bs.year };
  } catch {
    return null;
  }
}

// The same rule as the HR overview's attendance rate (dashboard PRESENT_FOR_RATE and NOT_SCHEDULED): a day counts when
// it was a working day, and as attended when the person worked it, from home or for half of it.
const PRESENT = new Set(['Present', 'HalfDay', 'HalfDayLeave', 'WFH', 'Travel']);
const OFF = new Set(['Holiday', 'WeeklyOff', 'OffShift', 'Unscheduled']);

/**
 * This month's attendance: working days before today and the days attended among them (today is not over yet, so it
 * is not yet a miss), the rate (null with no working day yet), and days with a late arrival up to and including today,
 * since a late clock-in today is already a fact; this is the count the attendance page's "late" filter shows.
 */
export function attendanceSummary(days, today) {
  const rows = (days ?? []).filter((d) => iso(d.local_date) && d.local_date <= today);
  const working = rows.filter((d) => d.local_date < today && !OFF.has(d.status));
  const present = working.filter((d) => PRESENT.has(d.status)).length;
  return {
    working: working.length,
    present,
    rate: working.length ? (100 * present) / working.length : null,
    late: rows.filter((d) => num(d.late_min) > 0).length,
  };
}
