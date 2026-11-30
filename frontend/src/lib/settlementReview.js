/**
 * The settlement review of an exit (EV-6), RigoHR's Separation Process: the four steps (Leave, Loans and recoveries,
 * Pay, Approval), each with a dot-and-word status, and the bodies the review sends.
 */

const num = (v) => (v === null || v === undefined || v === '' ? 0 : Number(v));

/** The four steps of the review, as RigoHR's wizard names them. */
export const SETTLEMENT_STEPS = [
  { key: 'leave', label: 'Leave' },
  { key: 'loans', label: 'Loans and recoveries' },
  { key: 'pay', label: 'Pay' },
  { key: 'approval', label: 'Approval' },
];

/** The Approval step: where the final-settlement run is. */
export function runStatus(s) {
  const run = s?.run;
  if (!run) return { tone: 'neutral', label: 'No run yet' };
  if (run.locked) return { tone: 'success', label: 'Paid' };
  if (s.stale) return { tone: 'warning', label: 'Calculate again' };
  const by = {
    draft: { tone: 'neutral', label: 'Draft' },
    computed: { tone: 'info', label: 'Calculated' },
    reviewed: { tone: 'info', label: 'Reviewed' },
    approved: { tone: 'info', label: 'Approved' },
    cancelled: { tone: 'neutral', label: 'Cancelled' },
  };
  return by[run.status] ?? { tone: 'info', label: run.status };
}

/** The review as a whole: open while it can change, paid once its run is locked. */
export function reviewStatus(s) {
  if (!s || s.required === false) return { tone: 'neutral', label: 'Not needed' };
  if (s.status === 'paid') return { tone: 'success', label: 'Paid' };
  if (s.stale) return { tone: 'warning', label: 'Changed since the run was calculated' };
  return { tone: 'info', label: 'Open' };
}

/** What a loan leaves outstanding after the payroll and outside parts; an error when they add up to more. */
export function loanSplit(loan, payroll, outside) {
  const owed = num(loan?.outstanding);
  const p = num(payroll);
  const o = num(outside);
  if (p < 0 || o < 0) return { left: owed, error: 'Amounts cannot be negative' };
  const left = Math.round((owed - p - o) * 100) / 100;
  if (left < 0) return { left: 0, error: `More than the ${owed.toFixed(2)} outstanding` };
  return { left, error: null };
}

/** Days for a leave type: an error when more than the balance (or negative). */
export function leaveDaysError(row, days) {
  if (days === '' || days === null || days === undefined) return null;
  const d = Number(days);
  if (Number.isNaN(d) || d < 0) return 'Days cannot be negative';
  if (d > Math.max(num(row?.balance), 0)) return `More than the balance of ${row.balance} days`;
  return null;
}

/** A money value typed into a field as the API wants it ("1500.00"), or null when empty. */
export function moneyText(v) {
  if (v === '' || v === null || v === undefined) return null;
  const n = Number(v);
  return Number.isNaN(n) ? null : n.toFixed(2);
}

/** The PUT body for one decision: a leave type's days, a loan's split or a head's final amount (null = default). */
export function decision(kind, row, value) {
  const note = (value.note ?? '').trim() || null;
  if (kind === 'leave') {
    const days = value.days === '' || value.days === null || value.days === undefined ? null : String(value.days);
    return { leave: [{ leaveTypeId: row.leaveTypeId, days, note }] };
  }
  if (kind === 'loan') {
    return {
      loans: [
        {
          loanId: row.loanId,
          payroll: moneyText(value.payroll),
          outside: moneyText(value.outside) ?? '0.00',
          receivedOn: value.receivedOn || null,
          note,
        },
      ],
    };
  }
  return { heads: [{ code: row.code, amount: moneyText(value.amount), note }] };
}
