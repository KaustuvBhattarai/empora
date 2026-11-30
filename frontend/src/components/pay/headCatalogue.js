/**
 * Rigo's Incomes and Deductions list on Structures (PS-16): Incomes, Deductions or the rest (employer contributions and
 * statistical heads); Active or Archived; a search and a method filter; and the columns Order, Name, Code, Method,
 * Tax, Unpaid leave, Treatment, Tax payment and State, in words.
 */

export const KINDS = [
  { value: 'incomes', label: 'Incomes' },
  { value: 'deductions', label: 'Deductions' },
  { value: 'other', label: 'Employer, non-cash and statistical' },
];

export const STATES = [
  { value: 'active', label: 'Active' },
  { value: 'archived', label: 'Archived' },
];

const METHODS = {
  fixed: 'Fixed',
  percent: 'Percent',
  variable: 'Variable',
  festival: 'Festival',
  loan: 'Loan',
  calculated: 'Calculated',
  daily_rate: 'Daily rate',
  hourly_rate: 'Hourly rate',
  unit_rate: 'Unit rate',
};

export const methodText = (m) => METHODS[m] ?? (m ? String(m).replace(/_/g, ' ') : '—');

export const kindOf = (c) => (c.type === 'earning' ? 'incomes' : c.type === 'deduction' ? 'deductions' : 'other');

/** The methods present in a list, for the filter. */
export function methodOptions(list) {
  return [...new Set((list ?? []).map((c) => c.method).filter(Boolean))].sort().map((m) => ({ value: m, label: methodText(m) }));
}

/** The heads one tab shows: kind, state, method and a search over code and name. */
export function filterHeads(list, { kind = 'incomes', state = 'active', method = null, q = '' } = {}) {
  const needle = q.trim().toLowerCase();
  return (list ?? [])
    .filter((c) => kindOf(c) === kind)
    .filter((c) => (state === 'archived' ? !c.active : c.active))
    .filter((c) => !method || c.method === method)
    .filter((c) => !needle || c.code.toLowerCase().includes(needle) || (c.name_en ?? '').toLowerCase().includes(needle));
}

const earning = (c) => c.type === 'earning';

// Deemed (non-cash) income is always taxable (PS-20).
export const taxText = (c) => (c.type === 'deemed' ? 'Taxable' : earning(c) ? (c.taxable ? 'Taxable' : 'Not taxable') : '—');
export const unpaidLeaveText = (c) => (c.depends_on_payment_days ? 'Deducted' : 'Not deducted');
export const treatmentText = (c) => (earning(c) && c.taxable ? (c.tax_treatment === 'one_time' ? 'One time' : 'Regular') : '—');
export const taxPaymentText = (c) => (earning(c) && c.taxable ? (c.tax_on_payment ? 'On payment' : 'Annual calculation') : '—');
export const stateText = (c) => (c.active ? 'Active' : 'Archived');
