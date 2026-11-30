/** Allowance types and requests (Rigo's Allowance Types and Allowance Request): the words and the form bodies. */
import { fmtMoney } from './format';

export const UNITS = [
  { value: 'day', label: 'Days' },
  { value: 'count', label: 'Units' },
];
export const CALCS = [
  { value: 'amount', label: 'Amount per unit' },
  { value: 'rate', label: 'Rate of the day’s wage' },
];
export const REQUEST_STATUS = {
  pending: 'Pending',
  approved: 'Approved',
  rejected: 'Rejected',
  cancelled: 'Cancelled',
  posted: 'Posted',
  paid: 'Paid',
};

const n = (x) => (x === null || x === undefined || x === '' ? null : Number(x));

/** "3 days", "1 unit". */
export function unitsText(units, unit) {
  const v = Number(units);
  const word = unit === 'day' ? 'day' : 'unit';
  return `${v} ${word}${v === 1 ? '' : 's'}`;
}

/** What one unit pays, in words. */
export function paysText(t) {
  const per = t.unit === 'day' ? 'a day' : 'a unit';
  return t.calc === 'rate' ? `${t.rate} of the day’s wage ${per}` : `${fmtMoney(t.amount)} ${per}`;
}

/** Who may ask for it, in words; empty lists mean everyone. */
export function eligibilityText(t, positions = [], categories = []) {
  const name = (list, id) => list.find((x) => x.id === id)?.name ?? 'unknown';
  const parts = [
    ...t.eligibleLevels,
    ...t.eligibleDesignationIds.map((id) => name(positions, id)),
    ...t.eligibleCategoryIds.map((id) => name(categories, id)),
  ];
  return parts.length ? parts.join(', ') : 'Everyone';
}

export const EMPTY_TYPE = {
  name: '',
  code: '',
  componentCode: null,
  unit: 'day',
  calc: 'amount',
  amount: '',
  rate: '',
  maxUnits: '',
  eligibleLevels: [],
  eligibleDesignationIds: [],
  eligibleCategoryIds: [],
};

export const typeForm = (t) =>
  t
    ? {
        name: t.name,
        code: t.code,
        componentCode: t.componentCode,
        unit: t.unit,
        calc: t.calc,
        amount: t.amount ?? '',
        rate: t.rate ?? '',
        maxUnits: t.maxUnits ?? '',
        eligibleLevels: t.eligibleLevels,
        eligibleDesignationIds: t.eligibleDesignationIds,
        eligibleCategoryIds: t.eligibleCategoryIds,
      }
    : { ...EMPTY_TYPE };

export function typeBody(f) {
  return {
    name: f.name.trim(),
    ...(f.code.trim() ? { code: f.code.trim().toUpperCase() } : {}),
    componentCode: f.componentCode,
    unit: f.unit,
    calc: f.calc,
    amount: f.calc === 'amount' ? n(f.amount) : null,
    rate: f.calc === 'rate' ? n(f.rate) : null,
    maxUnits: n(f.maxUnits),
    eligibleLevels: f.eligibleLevels,
    eligibleDesignationIds: f.eligibleDesignationIds,
    eligibleCategoryIds: f.eligibleCategoryIds,
  };
}

export const typeValid = (f) =>
  !!f.name.trim() &&
  !!f.componentCode &&
  (f.calc === 'amount' ? n(f.amount) > 0 : n(f.rate) > 0) &&
  (f.maxUnits === '' || n(f.maxUnits) > 0);

/** Days between two ISO dates, both counted. */
export function daysIn(from, to) {
  if (!from || !to) return 0;
  return Math.round((Date.parse(to) - Date.parse(from)) / 86400000) + 1;
}

export const requestValid = (f, type) =>
  !!type &&
  !!f.fromDate &&
  !!f.toDate &&
  f.toDate >= f.fromDate &&
  Number(f.units) > 0 &&
  (type.unit !== 'day' || Number(f.units) <= daysIn(f.fromDate, f.toDate)) &&
  (type.maxUnits === null || Number(f.units) <= type.maxUnits) &&
  !!f.reason.trim();
