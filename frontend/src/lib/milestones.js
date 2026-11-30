/**
 * Rigo's Employee Milestone lists (docs/rigo-parity CH-17): the tabs under Rigo's names, the month quick picks, and the
 * query a list sends (the same query the download sends, so the two agree).
 */

export const LISTS = [
  { value: 'expired_contract', label: 'Expired contract' },
  { value: 'contract_end', label: 'Expiring contract' },
  { value: 'retirement', label: 'Retirement' },
  { value: 'service', label: 'Milestone' },
];

export const MONTH_PICKS = ['1', '3', '6', '12'];

export const LIST_DEFAULTS = { within: '30', months: '6', monthsTo: '', branchId: '', orgUnitId: '' };

const whole = (v, min, max) => {
  const n = Number(v);
  return Number.isInteger(n) && n >= min && n <= max ? n : null;
};

/** The query for a list: the window in days (not for expired contracts), the months for service, and the filters. */
export function listQuery(kind, f) {
  const q = { kind };
  if (kind !== 'expired_contract') q.days = whole(f.within, 1, 3660) ?? 30;
  if (kind === 'service') {
    q.months = whole(f.months, 1, 600) ?? 6;
    const to = whole(f.monthsTo, 1, 600);
    if (to && to >= q.months) {
      q.monthsTo = to;
      delete q.days;
    }
  }
  if (f.branchId) q.branchId = f.branchId;
  if (f.orgUnitId) q.orgUnitId = f.orgUnitId;
  return q;
}

/** What the list holds, in a sentence for the count line and the empty state. */
export function listSummary(kind, q) {
  if (kind === 'expired_contract') return 'Active people whose contract has ended';
  if (kind === 'contract_end') return `Contracts ending in the next ${q.days} days`;
  if (kind === 'retirement') return `Retirements in the next ${q.days} days, and anyone past the age`;
  if (q.monthsTo) return `People with ${q.months} to ${q.monthsTo} months of service today`;
  return `People completing ${q.months} ${q.months === 1 ? 'month' : 'months'} of service in the next ${q.days} days`;
}
