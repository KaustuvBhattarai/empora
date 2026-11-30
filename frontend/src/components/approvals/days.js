/*
 * The days a request is about, and the weeks the card's mini calendar draws around them. Dates are ISO (AD) strings,
 * as the API sends them; the calendar shows them in Bikram Sambat. No React here, so it is tested in Node.
 */
import { BS_MONTH_NAMES_EN } from '@/lib/bs-calendar';
import { safe, shiftAd } from '../../lib/bs';
import { todayNpt } from '../../lib/format';

const ISO = /^\d{4}-\d{2}-\d{2}/;
const isoOf = (v) => (typeof v === 'string' && ISO.test(v) ? v.slice(0, 10) : null);

/** Sunday 0 … Saturday 6 of an ISO date. */
export function weekdayOf(ad) {
  return new Date(`${ad}T00:00:00Z`).getUTCDay();
}

function range(from, to) {
  const f = isoOf(from);
  const t = isoOf(to) ?? f;
  if (!f || !t) return null;
  return f <= t ? { from: f, to: t } : { from: t, to: f };
}

/**
 * The days a request asks about as {from, to}, or null when it is not about days (a letter, a payroll run, a job
 * offer). Leave and travel have a range; a correction, overtime, a shift swap or a manual punch has one day; a
 * timesheet has its week.
 */
export function requestDays(item) {
  const s = item?.summary ?? {};
  switch (item?.objectType) {
    case 'leave_request':
    case 'travel_request':
      return range(s.from, s.to);
    case 'regularisation_request':
      return range(s.local_date, s.to_date ?? s.local_date);
    case 'ot_request':
    case 'shift_swap':
      return range(s.local_date, s.local_date);
    case 'timesheet':
      return range(s.weekStart, s.weekEnd);
    case 'attendance_change_request':
      if (s.kind === 'time_request') return range(s.from, s.to);
      return s.kind === 'manual_punch' || s.kind === 'void_punch' ? range(s.localDate, s.localDate) : null;
    default:
      return null;
  }
}

/** The Sunday on or before a date, and the Saturday on or after it (Nepal's week starts on Sunday). */
export const weekStart = (ad) => shiftAd(ad, -weekdayOf(ad));
export const weekEnd = (ad) => shiftAd(ad, 6 - weekdayOf(ad));

function monthLabel(first, last) {
  const a = safe(first);
  const b = safe(last);
  if (!a || !b) return '';
  const name = (x) => BS_MONTH_NAMES_EN[x.month - 1];
  if (a.year === b.year && a.month === b.month) return `${name(a)} ${a.year}`;
  if (a.year === b.year) return `${name(a)} – ${name(b)} ${a.year}`;
  return `${name(a)} ${a.year} – ${name(b)} ${b.year}`;
}

/**
 * The weeks (Sunday to Saturday) around a range, for the mini calendar: `rows` of seven cells, or `{gap: n}` where a
 * long range leaves n weeks out (it keeps its first two and last two weeks), and `label`, the BS month or months the
 * drawn weeks show ("Mangsir 2083", "Mangsir – Poush 2083"). A cell is {ad, day, weekday, inRange, first, last}; `day`
 * is the BS day of the month, null outside the BS calendar table.
 */
export function calendarWeeks(from, to, { maxWeeks = 6 } = {}) {
  const r = range(from, to);
  if (!r) return { rows: [], label: '' };
  const starts = [];
  for (let s = weekStart(r.from); s <= r.to; s = shiftAd(s, 7)) starts.push(s);
  const week = (start) => ({
    cells: Array.from({ length: 7 }, (_, i) => {
      const ad = shiftAd(start, i);
      return {
        ad,
        day: safe(ad)?.day ?? null,
        weekday: i,
        inRange: ad >= r.from && ad <= r.to,
        first: ad === r.from,
        last: ad === r.to,
      };
    }),
  });
  const rows =
    starts.length > maxWeeks
      ? [...starts.slice(0, 2).map(week), { gap: starts.length - 4 }, ...starts.slice(-2).map(week)]
      : starts.map(week);
  return { rows, label: monthLabel(starts[0], weekEnd(starts[starts.length - 1])) };
}

/**
 * Days off from GET /shifts/calendar days: a Map of date -> {weeklyOff, holiday}, where `holiday` names the holidays
 * that are a day off for everyone they cover (an optional holiday is a working day unless someone elects it).
 */
export function offDayMap(days) {
  const out = new Map();
  for (const d of days ?? []) {
    const names = (d.holidays ?? []).filter((h) => h.applies !== false && !h.optional).map((h) => h.name_en);
    out.set(d.date, { weeklyOff: !!d.weeklyOff, holiday: names.filter(Boolean).join(', ') || null });
  }
  return out;
}

/** Whether a date is a day off: from the calendar when it covers the date, else Saturday, Nepal's weekly holiday. */
export function offDay(ad, map) {
  const m = map?.get(ad);
  if (m) return { off: m.weeklyOff || !!m.holiday, holiday: m.holiday };
  return { off: weekdayOf(ad) === 6, holiday: null };
}

/**
 * The span of dates to ask the server about for a set of ranges: from the first range's Sunday to the last range's
 * Saturday, at most `maxDays` long (GET /shifts/calendar takes up to 400 days). Null when there are no ranges.
 */
export function spanOf(ranges, { pad = true, maxDays = 400 } = {}) {
  const rs = ranges.filter(Boolean);
  if (!rs.length) return null;
  let from = rs.reduce((m, x) => (x.from < m ? x.from : m), rs[0].from);
  let to = rs.reduce((m, x) => (x.to > m ? x.to : m), rs[0].to);
  if (pad) {
    from = weekStart(from);
    to = weekEnd(to);
  }
  const last = shiftAd(from, maxDays - 1);
  return { from, to: to > last ? last : to };
}

// ------------------------------------------------------------------ dates in words

const parts = (ad) => {
  const bs = safe(ad);
  return bs ? { day: bs.day, month: BS_MONTH_NAMES_EN[bs.month - 1], year: bs.year } : null;
};

/** "14 Mangsir" in Bikram Sambat, with the year only when it is not this year's. */
function oneDay(ad, today) {
  const x = parts(ad);
  if (!x) return ad;
  return `${x.day} ${x.month}${x.year === safe(today)?.year ? '' : ` ${x.year}`}`;
}

/** Two dates joined by `word`, the month said once when both share it: "14 and 18 Mangsir", "30 Mangsir to 2 Poush". */
function twoDays(first, last, word, today) {
  const a = parts(first);
  const b = parts(last);
  if (a && b && a.year === b.year && a.month === b.month) return `${a.day} ${word} ${oneDay(last, today)}`;
  return `${oneDay(first, today)} ${word} ${oneDay(last, today)}`;
}

/**
 * Dates in words, in Bikram Sambat, the year only when it is not this year: "14 Mangsir"; two dates "14 and 15
 * Mangsir"; more, as a span "14 to 18 Mangsir" (or "14 and 18 Mangsir" with `spanWord: 'and'`, for "between …").
 */
export function datesLabel(dates, { spanWord = 'to', today = todayNpt() } = {}) {
  const xs = (dates ?? []).filter(Boolean);
  if (!xs.length) return '';
  if (xs.length === 1) return oneDay(xs[0], today);
  return twoDays(xs[0], xs[xs.length - 1], xs.length === 2 ? 'and' : spanWord, today);
}

/** One day in words: "14 Mangsir" (with the year when it is not this year's). */
export function dayLabel(ad, { today = todayNpt() } = {}) {
  return ad ? oneDay(ad, today) : '';
}

/** A span of days in words: "17 Mangsir", "17 to 20 Mangsir", "28 Mangsir to 1 Poush". */
export function spanLabel(from, to, { today = todayNpt() } = {}) {
  if (!from) return '';
  return !to || to === from ? oneDay(from, today) : twoDays(from, to, 'to', today);
}
