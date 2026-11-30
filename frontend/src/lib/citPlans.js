/** CIT plans (Rigo's Monthly CIT Table, PP-18): the fiscal year's months, the edit form and its body. */
import { BS_MONTH_NAMES_EN } from './bs-calendar';

/** Shrawan … Ashadh: fiscal month 1 is BS month 4. */
export const FY_MONTHS = Array.from({ length: 12 }, (_, i) => BS_MONTH_NAMES_EN[(i + 3) % 12]);

export const METHODS = [
  { value: 'fixed', label: 'Fixed' },
  { value: 'percent', label: 'Percent' },
  { value: 'optimum', label: 'Optimum' },
];

const num = (x) => (x === null || x === undefined || x === '' ? null : Number(x));

/** Rigo's Recalculate: every month the plan's amount. */
export const recalc = (amount) => Array(12).fill(amount === '' || amount === null ? '' : String(amount));

export function planForm(p, employeeId = null) {
  return {
    employeeId: p?.employeeId ?? employeeId,
    method: p?.method ?? 'fixed',
    amount: p?.amount ?? '',
    rate: p?.rate ? String(Number(p.rate) * 100) : '',
    baseCodes: p?.baseCodes ?? ['BASIC'],
    autoProvision: p?.autoProvision ?? false,
    externalAnnual: p?.externalAnnual ?? '0',
    accountNo: p?.accountNo ?? '',
    months: p?.months?.length === 12 ? p.months : recalc(p?.amount ?? ''),
    note: p?.note ?? '',
  };
}

/** The API body; the rate is entered as a percent. */
export function planBody(f, fiscalYearStart) {
  const percent = f.method === 'percent';
  return {
    employeeId: f.employeeId,
    fiscalYearStart,
    method: f.method,
    amount: percent ? null : num(f.amount),
    rate: percent ? num(f.rate) / 100 : null,
    baseCodes: percent ? f.baseCodes : [],
    autoProvision: f.autoProvision,
    externalAnnual: num(f.externalAnnual) ?? 0,
    accountNo: f.accountNo,
    months: percent ? null : f.months.map((m) => num(m) ?? 0),
    note: f.note,
  };
}

export const planValid = (f) =>
  !!f.employeeId &&
  (f.method === 'percent'
    ? num(f.rate) > 0 && num(f.rate) <= 100 && f.baseCodes.length > 0
    : f.months.every((m) => m !== '' && num(m) >= 0)) &&
  (num(f.externalAnnual) ?? 0) >= 0;

/** "10% of BASIC" or the year's total. */
export function planSummary(p) {
  if (p.method === 'percent') return `${Number(p.rate) * 100}% of ${p.baseCodes.join(' + ')}`;
  const total = (p.months ?? []).reduce((a, m) => a + Number(m || 0), 0);
  return `${total.toLocaleString('en-IN')} a year`;
}
