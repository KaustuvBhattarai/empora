import { groupDigits } from '../../lib/format';

/*
 * Pure helpers for the payslip pages (My pay, Payslips and one payslip): grouping the lines of a statement, the
 * status of a payslip, the earnings-versus-deductions bar and the swipe between months. No React here, so each rule
 * is tested on its own (payslip.test.js).
 */

const num = (v) => {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
};

/** Rounds to paisa, so a sum of decimal strings does not carry floating-point dust (0.1 + 0.2). */
const paisa = (n) => Math.round(n * 100) / 100;

/** The sum of the `amount` of each line, or of `key` on each row. */
export function sumOf(rows, key = 'amount') {
  return paisa((rows ?? []).reduce((a, r) => a + num(r?.[key]), 0));
}

/**
 * The lines a statement shows, in their order: earnings, deductions and what the employer pays on top. Lines of zero
 * are left out, and so are the statistical ones (gross and taxable pay), which the totals already show.
 */
export function groupLines(lines) {
  const of = (type) => (lines ?? []).filter((l) => l.type === type && num(l.amount) !== 0);
  return { earnings: of('earning'), deductions: of('deduction'), employer: of('employer_contribution'), noncash: of('deemed') };
}

/** "Arrears run" for an extra run, or its own name ("Dashain Bonus", PP-15); nothing for the regular monthly run. */
export function runTypeLabel(type, name) {
  if (name) return name;
  if (!type || type === 'regular') return null;
  const words = String(type).replace(/_/g, ' ');
  return `${words.charAt(0).toUpperCase()}${words.slice(1)} run`;
}

/**
 * The status of a payslip as a tone and a word (StatusPill). An employee only ever sees published payslips; payroll
 * staff also see the ones of a run that is not published yet. A payment on hold says so first.
 */
export function payslipStatus(p) {
  if (p?.held?.status === 'releasing') return { tone: 'info', label: 'Being released' };
  if (p?.held) return { tone: 'warning', label: 'On hold' };
  if (p?.published_at) return { tone: 'success', label: 'Published' };
  if (p?.locked_at) return { tone: 'info', label: 'Locked, not published' };
  return { tone: 'neutral', label: 'Draft' };
}

/**
 * The widths (in %) of the two segments of the earnings-versus-deductions bar, or null when there is nothing to draw.
 * A small share is kept at 2% so it stays visible beside the gap between the segments.
 */
export function splitShares(earnings, deductions) {
  const e = Math.max(0, num(earnings));
  const d = Math.max(0, num(deductions));
  const total = e + d;
  if (total <= 0) return null;
  let share = (d / total) * 100;
  if (d > 0 && share < 2) share = 2;
  if (e > 0 && share > 98) share = 98;
  return { earnings: paisa(100 - share), deductions: paisa(share) };
}

/** True when an amount has paisa to show (67,989.50), false for whole rupees (67,989.00). */
export function hasPaisa(value) {
  return Math.round(Math.abs(num(value)) * 100) % 100 !== 0;
}

/**
 * An amount in the parts a headline figure draws: the sign, the currency, the rupees with Indian grouping and the
 * paisa. `decimals` is 0 or 2; by default the paisa are shown only when there are any.
 */
export function moneyParts(value, decimals) {
  const n = num(value);
  const places = decimals ?? (hasPaisa(n) ? 2 : 0);
  const [whole, fraction] = Math.abs(n).toFixed(places).split('.');
  const sign = n < 0 && Number(Math.abs(n).toFixed(places)) !== 0 ? '−' : '';
  return { sign, currency: 'NPR', whole: groupDigits(whole), fraction: fraction ? `.${fraction}` : '' };
}

/** The parts of moneyParts as one string, written as fmtMoney writes money ("−NPR 1,17,017"). */
export function moneyText(value, decimals) {
  const p = moneyParts(value, decimals);
  return `${p.sign}${p.currency} ${p.whole}${p.fraction}`;
}

/** Totals of a year's payslips (the list rows): net, gross, tax deducted and how many. */
export function yearTotals(rows) {
  return { net: sumOf(rows, 'net'), gross: sumOf(rows, 'gross'), tds: sumOf(rows, 'tds'), count: (rows ?? []).length };
}

/** The fiscal year (its first BS year) that a BS month belongs to: Shrawan (month 4) starts the year. */
export function fiscalYearOf(bsYear, bsMonth) {
  return bsMonth >= 4 ? bsYear : bsYear - 1;
}

/** "FY 2083/84". */
export function fyLabel(start) {
  return `FY ${start}/${String(start + 1).slice(-2)}`;
}

/** A count of days or hours with its decimals only when it has any: 29, 29.5 (the API sends "29.00"). */
export function trimmed(value) {
  const n = num(value);
  return Number.isInteger(n) ? String(n) : String(paisa(n));
}

/** "29 paid days", with ", 1 unpaid" when some days were unpaid. */
export function paidDaysText(paid, unpaid) {
  const p = num(paid);
  const u = num(unpaid);
  const text = `${trimmed(p)} paid ${p === 1 ? 'day' : 'days'}`;
  return u > 0 ? `${text}, ${trimmed(u)} unpaid` : text;
}

/*
 * Moving between months on the hero card. The payslips come newest first, so index 0 is the latest; an earlier month
 * is index + 1 and a later one index − 1. On screen the months run left to right in time, as a calendar does: the
 * earlier month is to the left, so a swipe to the right (or the left arrow key) brings it in.
 */

/** The index `delta` steps from `index`, kept inside the `count` payslips. */
export function stepIndex(index, delta, count) {
  if (count <= 0) return 0;
  return Math.min(count - 1, Math.max(0, index + delta));
}

/**
 * How far the card follows a finger that has moved `dx` px. It follows one to one while there is a month that way;
 * past the last month it gives a little and resists, so the end is felt rather than hit.
 */
export function followOffset(dx, { canEarlier, canLater, width }) {
  const open = dx > 0 ? canEarlier : canLater;
  const w = Math.max(1, width || 1);
  if (!open) {
    const limit = Math.min(56, w * 0.15);
    return Math.sign(dx) * limit * (1 - Math.exp(-Math.abs(dx) / (limit * 2)));
  }
  const soft = w * 0.6;
  if (Math.abs(dx) <= soft) return dx;
  return Math.sign(dx) * (soft + (Math.abs(dx) - soft) * 0.35);
}

/**
 * What a finished swipe does: +1 for the earlier month (a swipe to the right), −1 for the later one (to the left),
 * 0 for neither. A swipe counts when it goes far enough (about a fifth of the card) or is a quick flick.
 */
export function swipeStep({ dx, dt, width }) {
  const dist = Math.abs(num(dx));
  if (dist === 0) return 0;
  const far = dist >= Math.max(48, num(width) * 0.18);
  const flick = dist >= 24 && num(dt) > 0 && dist / num(dt) >= 0.45;
  if (!far && !flick) return 0;
  return dx > 0 ? 1 : -1;
}

/** The month a swipe or key would bring in, or null at either end. */
export function neighbour(index, step, count) {
  const next = index + step;
  return next >= 0 && next < count ? next : null;
}

/**
 * The tax of one payslip in plain words, from the tax the payroll engine worked out for it (`tax`, the detail
 * answer's `tax`) and the tax deducted (`tds`). Null when the engine's figures are missing or the deduction was not
 * the even spread (tax deducted in full at once, or changed by hand), so the sentence is never wrong.
 */
export function taxSpread(tax, tds) {
  if (!tax) return null;
  const months = Number(tax.remainingMonths);
  const annual = Number(tax.annualTax);
  const before = Number(tax.ytdTdsPaid);
  const now = Number(tds);
  if (![months, annual, before, now].every(Number.isFinite) || months < 1) return null;
  const due = paisa(Math.max(0, annual - before));
  if (Math.abs(due / months - now) > 1) return null;
  return { annual, before, due, months };
}
