/**
 * Payroll reports as Rigo lays them out for HKU (docs/rigo-parity/09-payroll-reports.md PR-11): the report catalogue in
 * Rigo's three groups and names, and the shared filters every report takes (period, branch, department, level, status,
 * bank, unit, employee group, employee). The filters live in the page's URL, so moving between reports keeps them.
 */

export const GROUPS = ['Monthly Pay Reports', 'Analytics and Summary', 'Annual Pay Reports', 'Letters'];

/**
 * Each report: `key` is its address (/payroll/reports#key), `uses` the filters its bar shows:
 *   month     a processed pay month         fy         a fiscal year with locked payslips
 *   range     Starting and Ending period (processed months)
 *   placement unit, branch, department, level, status and bank
 *   group     All, Active or Retired        employee   one employee
 *   run       one locked run of the month                bankpick   the report picks its own bank (no Bank filter)
 */
export const REPORTS = [
  {
    key: 'salary-sheet',
    group: 'Monthly Pay Reports',
    title: 'Monthly Salary Sheet',
    desc: "Everyone's pay heads for a month, every locked run added up or one run, with PAN, SSF, CIT and bank details.",
    keywords: ['salary sheet', 'pay sheet', 'payroll register'],
    uses: ['month', 'run', 'placement', 'group', 'employee'],
  },
  {
    key: 'salary-abstract',
    group: 'Monthly Pay Reports',
    title: 'Salary Abstract',
    desc: 'Totals of every income and deduction head for a month, the net salary paid and how it was paid, bank by bank.',
    keywords: ['abstract', 'component totals', 'payment mode'],
    uses: ['month', 'placement', 'group'],
  },
  {
    key: 'salary-transfer',
    group: 'Monthly Pay Reports',
    title: 'Salary Transfer Sheet',
    desc: 'Bank Pay and Cash Pay of a locked pay run: the account numbers and amounts to pay through each bank, and the bank files saved from it.',
    keywords: ['bank file', 'bank sheet', 'bank pay', 'cash pay'],
    uses: ['month', 'run', 'bankpick', 'placement', 'group', 'employee'],
  },
  {
    key: 'attendance-deduction-amount',
    group: 'Monthly Pay Reports',
    title: 'Attendance Deduction Amount',
    desc: 'Pay deducted for absence and leave without pay in the month, with the dates, the salary used and the amount.',
    keywords: ['absent', 'unpaid leave', 'lwp', 'loss of pay', 'deduction'],
    uses: ['month', 'placement', 'employee'],
  },
  {
    key: 'extra-work-hours',
    group: 'Monthly Pay Reports',
    title: 'Extra Work Hours',
    desc: 'Paid overtime for a date range in BS or AD: the days, time and pay of each overtime type, per person.',
    keywords: ['overtime', 'ot', 'extra hours', 'ot pay'],
    uses: ['month', 'placement', 'group', 'employee'],
  },
  {
    key: 'adjustment-in-payroll',
    group: 'Monthly Pay Reports',
    title: 'Adjustment in Payroll',
    desc: 'One-time amounts added to a month’s pay runs: the head, the calculated and final amounts, and who added them.',
    keywords: ['adjustment', 'one-time', 'inputs'],
    uses: ['month', 'placement', 'employee'],
  },
  {
    key: 'tax-deposit',
    group: 'Monthly Pay Reports',
    title: 'Tax Deposit Report',
    desc: 'The TDS and SST sheets of a month in the IRD e-TDS layout, ready to upload.',
    keywords: ['tds', 'sst', 'e-tds'],
    uses: ['month', 'placement', 'group', 'employee'],
  },
  {
    key: 'retirement-funds',
    group: 'Monthly Pay Reports',
    title: 'Retirement Fund Deposit',
    desc: 'SSF, provident fund, CIT and other fund contributions of a month, each in its portal layout.',
    keywords: ['ssf', 'cit', 'provident fund', 'other fund'],
    uses: ['month', 'placement', 'group', 'employee'],
  },
  {
    key: 'custom-retirement-fund',
    group: 'Monthly Pay Reports',
    title: 'Custom Retirement Fund',
    desc: 'Contributions to a fund other than SSF, PF and CIT, month by month over a range.',
    keywords: ['retirement', 'fund', 'other fund', 'custom'],
    uses: ['range', 'placement', 'employee'],
  },
  {
    key: 'pay-summary',
    group: 'Analytics and Summary',
    title: 'Pay Summary',
    desc: 'Pay heads of a month by branch, department, level, unit or job title, with a second grouping, the people, or a month to compare.',
    keywords: ['summary', 'pivot', 'compare'],
    uses: ['month', 'placement', 'group'],
  },
  {
    key: 'consolidated-salary-sheet',
    group: 'Analytics and Summary',
    title: 'Consolidated Salary Sheet',
    desc: "Each employee's pay heads added up over a range of months, with the months paid, joiners and leavers.",
    keywords: ['consolidated', 'salary consolidation', 'range'],
    uses: ['range', 'placement', 'group', 'employee'],
  },
  {
    key: 'pay-variance',
    group: 'Analytics and Summary',
    title: 'Pay Variance',
    desc: 'How pay changed run by run over a range, for one employee or a branch, department or level; or each person against the previous month, with the likely reasons.',
    keywords: ['variance', 'change'],
    uses: ['range', 'placement', 'group', 'employee'],
  },
  {
    key: 'pay-trend-analysis',
    group: 'Analytics and Summary',
    title: 'Pay Trend Analysis',
    desc: 'Up to three pay components month by month for the organisation or one branch, department or level, as a chart and a table.',
    keywords: ['trend', 'chart', 'pay trend'],
    uses: ['range', 'placement'],
  },
  {
    key: 'backdated-changes',
    group: 'Analytics and Summary',
    title: 'Pay Grouping and Backdated Changes',
    desc: 'Payslips locked before a transfer or designation change that takes effect in their month, with both placements.',
    keywords: ['backdated', 'transfer'],
    uses: ['month', 'placement', 'group', 'employee'],
  },
  {
    key: 'fixed-tax',
    group: 'Analytics and Summary',
    title: 'Fixed Tax Employees',
    desc: 'Everyone taxed at a fixed flat rate of their monthly taxable pay, or not taxed at all.',
    keywords: ['fixed tax', 'flat tax', 'no tax'],
    uses: [],
  },
  {
    key: 'employee-tax',
    group: 'Analytics and Summary',
    title: 'Employee Tax Summary',
    desc: "One employee's tax worked out line by line: a month as the payslip stored it, or the fiscal year (Employee Annual Tax Details).",
    keywords: ['employee tax', 'tax summary', 'annual tax details', 'tax working'],
    uses: [],
  },
  {
    key: 'remote-area-employees',
    group: 'Annual Pay Reports',
    title: 'Remote Area Employees',
    desc: 'Each remote-area posting of a fiscal year: the dates, days, place, class and the deduction it gives.',
    keywords: ['remote area', 'remote allowance', 'class'],
    uses: ['fy', 'employee'],
  },
  {
    key: 'annual-tax',
    group: 'Annual Pay Reports',
    title: 'Annual Tax Calculation',
    desc: "Each employee's income, deductions, slabs, tax liability and the tax deducted for a fiscal year.",
    keywords: ['annual tax', 'excess tds'],
    uses: ['fy', 'placement', 'employee'],
  },
  {
    key: 'annual-tax-summary',
    group: 'Annual Pay Reports',
    title: 'Annual Tax Summary',
    desc: 'TDS and SST withheld from each employee month by month over a range, with add-on runs separately or in their month.',
    keywords: ['tax summary', 'consolidated tax', 'tds', 'sst'],
    uses: ['range', 'placement', 'employee'],
  },
  {
    key: 'retirement-fund-statement',
    group: 'Annual Pay Reports',
    title: 'Retirement Fund Statement',
    desc: "One employee's SSF, provident fund and CIT deductions month by month.",
    keywords: ['pf statement', 'cit statement', 'ssf statement'],
    uses: ['range', 'employee'],
  },
  {
    key: 'leave-liability',
    group: 'Annual Pay Reports',
    title: 'Leave – Estimated Liability',
    desc: 'What unused encashable leave would cost if paid out on a date.',
    keywords: ['leave liability', 'encashment'],
    uses: ['placement', 'group', 'employee'],
  },
  {
    key: 'leave-encashments',
    group: 'Annual Pay Reports',
    title: 'Leave Encashment Details',
    desc: 'Leave paid out by locked final settlements, per leave type, for a fiscal year or one payment month.',
    keywords: ['leave encashed', 'leave encashment', 'settlement'],
    uses: ['fy', 'placement', 'group', 'employee'],
  },
  {
    key: 'settlements',
    group: 'Annual Pay Reports',
    title: 'Retirement Settlement Sheet',
    desc: 'Every final settlement locked in a range of pay months: pay, leave encashment, recoveries and net.',
    keywords: ['settlement sheet', 'final settlement', 'retirement settlement', 'exit'],
    uses: ['range', 'placement', 'group', 'employee'],
  },
  {
    key: 'certificates',
    group: 'Letters',
    title: 'Tax and Salary Certificate Letters',
    desc: 'A tax certificate or a salary certificate for one employee, ready to print.',
    keywords: ['certificate', 'tax certificate', 'salary certificate'],
    uses: [],
  },
];

export const reportByKey = (key) => REPORTS.find((r) => r.key === key) ?? null;

/** The filter defaults kept in the URL (an empty value is "all"). */
export const FILTER_DEFAULTS = {
  month: '',
  fy: '',
  from: '',
  to: '',
  branchId: '',
  orgUnitId: '',
  jobLevel: '',
  workerCategoryId: '',
  bank: '',
  businessUnit: '',
  population: 'all',
  employeeId: '',
};

/** `{ year, month }` of a "2083-5" month value, or null. */
export function parseMonth(value) {
  const m = /^(\d{4})-(\d{1,2})$/.exec(value ?? '');
  return m ? { year: Number(m[1]), month: Number(m[2]) } : null;
}

export const monthValue = (year, month) => `${year}-${month}`;

/** The pay months that have locked payslips, newest first, as select options. */
export function monthOptions(periods) {
  return (periods?.months ?? []).map((m) => ({ value: monthValue(m.bsYear, m.bsMonth), label: m.label }));
}

/** The fiscal years that have locked payslips, as select options. */
export function fyOptions(periods) {
  return (periods?.fiscalYears ?? []).map((y) => ({ value: String(y.start), label: y.label }));
}

/** The month a report shows: the one chosen if it was processed, else the latest locked month (null when none). */
export function pickMonth(chosen, periods) {
  const opts = monthOptions(periods);
  if (opts.some((o) => o.value === chosen)) return parseMonth(chosen);
  const l = periods?.latest;
  return l ? { year: l.bsYear, month: l.bsMonth } : null;
}

/** The fiscal year a report shows: the one chosen if it has payroll, else the newest that does (null when none). */
export function pickFy(chosen, periods) {
  const opts = fyOptions(periods);
  if (opts.some((o) => o.value === chosen)) return Number(chosen);
  return opts.length ? Number(opts[0].value) : null;
}

/**
 * The range a report shows, `{ from, to }` as `{ year, month }`: the months chosen if both were processed (in order),
 * else from the first processed month of the latest month's fiscal year to the latest month. Null when nothing is
 * processed.
 */
export function pickRange(filters, periods) {
  const months = periods?.months ?? [];
  if (!months.length) return null;
  const key = (m) => m.year * 100 + m.month;
  const known = (v) => {
    const m = parseMonth(v);
    return m && months.some((x) => x.bsYear === m.year && x.bsMonth === m.month) ? m : null;
  };
  const latest = { year: months[0].bsYear, month: months[0].bsMonth };
  const fyStart = latest.month >= 4 ? latest.year : latest.year - 1;
  const inFy = months.filter((x) => (x.bsYear === fyStart && x.bsMonth >= 4) || (x.bsYear === fyStart + 1 && x.bsMonth <= 3));
  const first = inFy.length ? { year: inFy[inFy.length - 1].bsYear, month: inFy[inFy.length - 1].bsMonth } : latest;
  const from = known(filters?.from) ?? first;
  const to = known(filters?.to) ?? latest;
  return key(from) <= key(to) ? { from, to } : { from: to, to: from };
}

/** A range as the API's `from` and `to` (YYYY-MM). */
export function rangeParams(range) {
  const ym = (m) => `${m.year}-${String(m.month).padStart(2, '0')}`;
  return range ? { from: ym(range.from), to: ym(range.to) } : null;
}

/** The locked runs of a month, newest data first as the API lists them. */
export function runsOf(periods, month) {
  if (!month) return [];
  return periods?.months?.find((m) => m.bsYear === month.year && m.bsMonth === month.month)?.runs ?? [];
}

const SHARED = ['branchId', 'orgUnitId', 'jobLevel', 'workerCategoryId', 'bank', 'businessUnit', 'employeeId'];

/** The query parameters of the shared filters a report uses (empty and "all" values left out). */
export function reportQuery(filters, uses) {
  const out = {};
  if (uses.includes('placement') || uses.includes('employee')) {
    for (const k of SHARED) {
      if (k === 'employeeId' ? !uses.includes('employee') : !uses.includes('placement')) continue;
      if (filters[k]) out[k] = filters[k];
    }
  }
  if (uses.includes('group') && filters.population && filters.population !== 'all') out.population = filters.population;
  return out;
}

/** How many of a report's own filters narrow it (for the "Clear filters" action). */
export function activeFilterCount(filters, uses) {
  return Object.keys(reportQuery(filters, uses)).length;
}

/** Reports matching a search, in catalogue order. */
export function searchReports(needle) {
  const n = (needle ?? '').trim().toLowerCase();
  if (!n) return REPORTS;
  return REPORTS.filter((r) => `${r.title} ${r.desc} ${r.group} ${r.keywords.join(' ')}`.toLowerCase().includes(n));
}

/** The Mark as paid reference: the names of the bank files saved for a run, once each (the reference holds 200
 * characters). */
export function paidReference(files) {
  const names = [...new Set((files ?? []).map((f) => f.filename))];
  return names.join(', ').slice(0, 200);
}

/** Money columns of a report table (right-aligned, totalled). */
export const MONEY_KEYS =
  /^(gross|taxable|sst|incomeTax|tds|SSF_EE|SSF_ER|PF_EE|PF_ER|GRATUITY|CIT|ssfTotal|pfTotal|retirementEmployee|retirementEmployer|taxableAfterDeductions|annualTax|balance|previousNet|net|difference|dailyRate|amount|paymentAmount|tdsAmount|basic|additional|cit|employee|employer|gratuity|salary|yearEndAmount|exitAmount)$/;
