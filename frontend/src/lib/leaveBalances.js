/**
 * Helpers for the leave balance screens: the year end with its pay-out (LV-3), the month-end closing balances and
 * their import (LV-6), and the sandwich exception dates (LV-1).
 */

/** Days as the leave screens show them: up to three decimals, no trailing zeros ("10", "5.5", "0.25"). */
export function fmtDays(v) {
  if (v === null || v === undefined || v === '') return '—';
  const n = Number(v);
  if (Number.isNaN(n)) return '—';
  const r = Math.round(n * 1000) / 1000;
  return String(r === 0 ? 0 : r);
}

/** "1 person, 10 days": what a pay run's year-end leave encashment covers. */
export function encashmentSummary(d) {
  const people = d?.people ?? 0;
  const days = fmtDays(d?.days ?? 0);
  return `${people} ${people === 1 ? 'person' : 'people'}, ${days} ${days === '1' ? 'day' : 'days'}`;
}

/** The state of a year-end encashment line, as a status: a dot and a word. */
export const ENCASHMENT_STATUS = {
  pending: { tone: 'warning', label: 'Payment waiting' },
  paid: { tone: 'success', label: 'Paid' },
  cancelled: { tone: 'neutral', label: 'Not paid' },
};

/** What the year end does with one balance, in words: "90 carried, 20 paid, 0.5 lapse". */
export function yearEndSplitText(r) {
  const parts = [];
  if (Number(r.carried) > 0) parts.push(`${fmtDays(r.carried)} carried`);
  if (Number(r.encashed) > 0) parts.push(`${fmtDays(r.encashed)} paid`);
  if (Number(r.lapsed) > 0) parts.push(`${fmtDays(r.lapsed)} lapse`);
  return parts.join(', ') || 'Nothing to close';
}

/** A closing balance typed in the month-end grid: days with up to three decimals (negative when overdrawn), else null. */
export function parseClosing(text) {
  const s = String(text ?? '').trim();
  if (!/^-?\d{1,4}(\.\d{1,3})?$/.test(s)) return null;
  return Number(s);
}

const thousandths = (n) => Math.round(Number(n) * 1000);

/**
 * The rows whose New EoM differs from the EoM shown, for POST /leave/adjustments: [{employeeId, newEom}]. Empty and
 * unreadable entries are left out (see invalidClosings).
 */
export function changedClosings(rows, edits) {
  const out = [];
  for (const r of rows ?? []) {
    const t = edits?.[r.employeeId];
    if (t === undefined || String(t).trim() === '') continue;
    const v = parseClosing(t);
    if (v === null) continue;
    if (thousandths(v) !== thousandths(r.eom)) out.push({ employeeId: r.employeeId, newEom: v });
  }
  return out;
}

/** The employee ids whose typed New EoM cannot be read as days. */
export function invalidClosings(edits) {
  return Object.entries(edits ?? {})
    .filter(([, t]) => String(t ?? '').trim() !== '' && parseClosing(t) === null)
    .map(([id]) => id);
}

/** "Everyone" or the employee, for a sandwich exception row. */
export function exceptionAppliesTo(r) {
  return r.appliesTo === 'all' ? 'Everyone' : `${r.nameEn ?? ''}${r.empCode ? ` (${r.empCode})` : ''}`.trim();
}

/** The rows of an import check that have problems, each with its problems joined: [{row, text}]. */
export function importProblems(result) {
  return (result?.rows ?? []).filter((r) => (r.errors ?? []).length > 0).map((r) => ({ row: r.row, text: r.errors.join('; ') }));
}
