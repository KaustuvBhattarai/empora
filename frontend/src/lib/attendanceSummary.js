import { adToBs, bsToAd } from './bs-calendar';

/** RigoHR's Attendance Summary allows at most this many days at once; the server refuses more. */
export const MAX_DAYS = 92;

const DAY_MS = 86_400_000;

/** Days from `from` to `to`, both counted ('YYYY-MM-DD'); 0 when either is missing or `to` is before `from`. */
export function periodDays(from, to) {
  if (!from || !to) return 0;
  const n = Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / DAY_MS) + 1;
  return n > 0 ? n : 0;
}

/** Why a period cannot be shown, or null. */
export function periodProblem(from, to) {
  if (!from || !to) return 'Choose the start and end dates.';
  if (periodDays(from, to) === 0) return 'The end date is before the start date.';
  if (periodDays(from, to) > MAX_DAYS) return `Choose a period of at most ${MAX_DAYS} days.`;
  return null;
}

/** The default period: from the first day of this Nepali month to today. */
export function thisBsMonthSoFar(today) {
  const bs = adToBs(today);
  return { from: bsToAd({ year: bs.year, month: bs.month, day: 1 }), to: today };
}

/** The grid report split for the screen: head-count rows (shown on top) and one row per employee. */
export function splitGrid(rows = []) {
  return { heads: rows.filter((r) => r.kind === 'headcount'), people: rows.filter((r) => r.kind !== 'headcount') };
}

/** Short or excess as a plain number with the word (no colour): "5.08 short", "1.25 excess", "0.00". */
export function shortExcess(balanceHours, word) {
  const n = String(balanceHours ?? '').replace(/^-/, '');
  return word ? `${n} ${word}` : n || '0.00';
}
