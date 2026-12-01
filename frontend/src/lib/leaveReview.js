/**
 * The logic of three leave review screens, kept out of the pages so it can be tested:
 * the sandwich exceptions page (LV-1), the year-end encashment review (LV-3) and the month-end view with its import
 * (LV-6). Display helpers for days live in lib/leaveBalances.js.
 */
import { fmtDays } from './leaveBalances';

// ---------------------------------------------------------------- sandwich exceptions (LV-1)

export const EMPTY_EXCEPTION = { appliesTo: 'all', employeeId: null, from: null, to: null, note: '' };

/** Whether the "Add exception" form can be sent: both dates in order, a note, and an employee when it is for one. */
export function exceptionReady(draft) {
  const d = draft ?? EMPTY_EXCEPTION;
  return Boolean(d.from && d.to && d.from <= d.to && (d.note ?? '').trim().length > 0 && (d.appliesTo === 'all' || d.employeeId));
}

/** The body of POST /leave/sandwich-exceptions: no employee means everyone. */
export function exceptionBody(draft) {
  return {
    from: draft.from,
    to: draft.to,
    note: draft.note.trim(),
    ...(draft.appliesTo === 'employee' && draft.employeeId ? { employeeId: draft.employeeId } : {}),
  };
}

/** The list query from the page's filters: only what is set. */
export function exceptionQuery(f) {
  return {
    ...(f?.from ? { from: f.from } : {}),
    ...(f?.to ? { to: f.to } : {}),
    ...(f?.employeeId ? { employeeId: f.employeeId } : {}),
  };
}

// ---------------------------------------------------------------- year-end review (LV-3)

/** What each "show" choice keeps of the year-end rows; "payouts" is a separate list. */
export const YEAR_END_FILTER = {
  pending: (r) => !r.applied,
  paid: (r) => r.encashed > 0,
  lapse: (r) => r.lapsed > 0 && !r.applied,
  all: () => true,
};

/** The rows a "show" choice keeps (an unknown choice shows what is still to apply). */
export function yearEndRows(rows, show) {
  return (rows ?? []).filter(YEAR_END_FILTER[show] ?? YEAR_END_FILTER.pending);
}

/** The line under a carried-forward figure: when it expires, or the limit. */
export function carryNote(r, fmtDate = (d) => d) {
  if (r.carriedExpiresOn) return `expires ${fmtDate(r.carriedExpiresOn)}`;
  return r.carryCap === null || r.carryCap === undefined ? 'no limit' : `limit ${fmtDays(r.carryCap)}`;
}

/** The line under a paid-out figure: why nothing is paid, or the limit. */
export function encashNote(r) {
  if (!r.encashable || r.encashCap === 0) return 'not paid at year end';
  return r.encashCap === null || r.encashCap === undefined ? 'no limit' : `limit ${fmtDays(r.encashCap)}`;
}

/** The toast after the year-end is applied. */
export function yearEndAppliedMessage(r) {
  const n = r.postings;
  return `${n} ledger ${n === 1 ? 'entry' : 'entries'} posted: ${fmtDays(r.summary.carriedDays)} days carried forward, ${fmtDays(r.summary.encashedDays)} paid out, ${fmtDays(r.summary.lapsedDays)} lapsed.`;
}

/** What the confirmation says the year-end will do (empty before the dry run arrives). */
export function yearEndConfirmMessage(s) {
  if (!s) return '';
  const people = `${s.employees} ${s.employees === 1 ? 'employee' : 'employees'}`;
  return `${fmtDays(s.carriedDays)} days carry forward, ${fmtDays(s.encashedDays)} days are paid out and ${fmtDays(s.lapsedDays)} days lapse for ${people}. The paid-out days leave the balance now and wait for a pay run: include them on a regular run's Inputs step, or a final settlement pays them. The ledger keeps every entry, and the run is recorded in the audit log.`;
}

/** Whether the year-end can be applied: there is something to close. */
export function canApplyYearEnd(s) {
  return Boolean(s) && s.pending > 0;
}

/** A reason is at least three characters (cancelling a pay-out line, saving month-end balances). */
export function reasonOk(reason) {
  return String(reason ?? '').trim().length >= 3;
}

/** The pay-out lines a person can still stop: only those waiting for a pay run. */
export function canCancelPayout(line) {
  return line?.status === 'pending';
}

// ---------------------------------------------------------------- month-end view and import (LV-6)

/** The last ended BS month before `today` ({year, month}). */
export function lastEndedMonth(today) {
  return today.month === 1 ? { year: today.year - 1, month: 12 } : { year: today.year, month: today.month - 1 };
}

/** The leave types the month-end grid offers: paid ones that run per balance (not per event), as Select data. */
export function monthEndTypeOptions(types) {
  return (types ?? [])
    .filter((t) => t.paid !== false && (t.event_days === null || t.event_days === undefined))
    .map((t) => ({ value: t.id, label: `${t.name_en} (${t.code})` }));
}

/** The grid query: the leave type, the month and the optional branch and department. */
export function monthEndQuery({ typeId, month, branchId, orgUnitId }) {
  return {
    typeId,
    bsYear: month.year,
    bsMonth: month.month,
    ...(branchId ? { branchId } : {}),
    ...(orgUnitId ? { orgUnitId } : {}),
  };
}

/** What the import check says: ready (with the before and after per type) or how many rows have problems. */
export function importCheckSummary(check) {
  if (!check) return null;
  if (check.ok) {
    const totals = (check.totals ?? []).map((t) => `${t.code}: ${fmtDays(t.before)} → ${fmtDays(t.after)} days`).join('; ');
    return { ok: true, text: `${check.count} ${check.count === 1 ? 'row' : 'rows'} ready.${totals ? ` ${totals}` : ''}` };
  }
  return { ok: false, text: `${check.errors} of ${check.count} rows have problems` };
}

/** The toast after an import: how many balances were posted and how many were already right. */
export function importDoneMessage(r) {
  return `${r.posted} ${r.posted === 1 ? 'balance' : 'balances'} posted; ${r.unchanged} already right.`;
}

/** The toast after saving closing balances in the grid. */
export function closingSavedMessage(r, fmtDate = (d) => d) {
  return `${r.posted} ${r.posted === 1 ? 'balance' : 'balances'} set as of ${fmtDate(r.asOf)}.`;
}

/** The first `limit` problems of an import check, and how many more there are. */
export function problemPage(problems, limit = 15) {
  return { shown: problems.slice(0, limit), more: Math.max(0, problems.length - limit) };
}
