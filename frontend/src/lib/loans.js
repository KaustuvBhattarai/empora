/**
 * Loans and advances as Rigo shows them (PS-10): the heads' kinds, each loan's state and the schedule states, and the
 * request a new loan or advance sends for each kind of head (Rigo's Add Loan or Advance wizard).
 */

/** Rigo's calculation methods of a loan or advance head. */
export const KIND_LABEL = { advance: 'Advance', loan: 'Loan Repayment', general_advance: 'General Advance' };

/** Rigo's payment schedule states, as a dot and a word. */
const STATE = {
  paid: { tone: 'success', label: 'Paid' },
  skip: { tone: 'warning', label: 'Skip' },
  pending: { tone: 'neutral', label: 'Pending' },
};

export function scheduleState(state) {
  return STATE[state] ?? { tone: 'neutral', label: state ?? '' };
}

/** A loan's state: Active, Paused, Completed (repaid) or Closed (closed with money still owed). */
export function loanState(loan) {
  if (loan.state === 'completed') return { tone: 'success', label: 'Completed' };
  if (loan.status === 'closed') return { tone: 'neutral', label: 'Closed' };
  if (loan.status === 'paused') return { tone: 'warning', label: 'Paused' };
  return { tone: 'info', label: 'Active' };
}

/** Everything recovered so far: before Empora (the Rigo balance) plus Empora's instalments. */
export function deductedOf(loan) {
  return (Number(loan.opening_repaid ?? 0) + Number(loan.repaid ?? 0)).toFixed(2);
}

const money = (v) => (Number.isFinite(Number(v)) && v !== '' && v !== null && v !== undefined ? Number(v).toFixed(2) : null);

/** The month-wise rows' total, to two decimals. */
export function monthWiseTotal(rows) {
  return rows.reduce((t, r) => t + (Number(r.amount) || 0), 0).toFixed(2);
}

/**
 * The body of POST /payroll/loans (and of the Calculate preview) for the wizard's form, or `{ error }` naming what is
 * missing. The fields follow the head's kind, as in Rigo: an Advance is paid over a number of instalments; a Loan
 * Repayment has both the number of repayments and the monthly repayment amount and a loan account; a General Advance
 * is a fixed monthly amount (from the instalments) or month-wise amounts.
 */
export function loanBody(form, scheme) {
  if (!scheme) return { error: 'Choose the type of loan or advance.' };
  const amount = money(form.amount);
  if (!amount || Number(amount) <= 0) return { error: 'Enter the amount.' };
  const body = { schemeId: scheme.id, principal: amount };
  if (form.employeeId) body.employeeId = form.employeeId;
  if (form.takenOn) body.takenOn = form.takenOn;
  if (form.note?.trim()) body.note = form.note.trim();
  if (scheme.kind === 'general_advance' && form.mode === 'month_wise') {
    const rows = (form.months ?? []).filter((r) => Number(r.amount) > 0);
    if (!rows.length) return { error: 'Add the months and their amounts.' };
    const seen = new Set();
    for (const r of rows) {
      const key = `${r.year}-${r.month}`;
      if (seen.has(key)) return { error: 'A month is listed twice.' };
      seen.add(key);
    }
    if (monthWiseTotal(rows) !== amount) return { error: `The months add up to ${monthWiseTotal(rows)}, not ${amount}.` };
    body.scheduleMode = 'month_wise';
    body.schedule = rows.map((r) => ({ bsYear: Number(r.year), bsMonth: Number(r.month), amount: money(r.amount) }));
    return body;
  }
  if (!form.startYear || !form.startMonth) return { error: 'Choose the month repayment starts from.' };
  body.scheduleMode = 'fixed';
  body.startBsYear = Number(form.startYear);
  body.startBsMonth = Number(form.startMonth);
  const n = Number(form.installments);
  if (scheme.kind === 'loan') {
    const emi = money(form.emi);
    if (!(n >= 1)) return { error: 'Enter the number of repayments.' };
    if (!emi || Number(emi) <= 0) return { error: 'Enter the monthly repayment amount.' };
    body.installments = n;
    body.emi = emi;
    if (form.accountRef?.trim()) body.accountRef = form.accountRef.trim();
    return body;
  }
  if (!(n >= 1)) return { error: 'Enter the number of instalments.' };
  body.installments = n;
  return body;
}
