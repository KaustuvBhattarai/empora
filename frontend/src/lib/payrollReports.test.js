import { describe, expect, it } from 'vitest';
import {
  FILTER_DEFAULTS,
  GROUPS,
  REPORTS,
  activeFilterCount,
  fyOptions,
  monthOptions,
  parseMonth,
  pickFy,
  pickMonth,
  reportQuery,
  runsOf,
  searchReports,
} from './payrollReports';

const periods = {
  months: [
    { bsYear: 2083, bsMonth: 6, label: 'Ashwin 2083', runs: [{ id: 'r6', type: 'regular' }] },
    {
      bsYear: 2083,
      bsMonth: 5,
      label: 'Bhadra 2083',
      runs: [
        { id: 'r5', type: 'regular' },
        { id: 'b5', type: 'bonus' },
      ],
    },
    { bsYear: 2083, bsMonth: 3, label: 'Ashadh 2083', runs: [{ id: 'r3', type: 'regular' }] },
  ],
  latest: { bsYear: 2083, bsMonth: 6 },
  fiscalYears: [
    { start: 2083, label: 'FY 2083/84' },
    { start: 2082, label: 'FY 2082/83' },
  ],
};

describe('payroll report catalogue', () => {
  it("puts every report in one of Rigo's groups, each with its own address", () => {
    for (const r of REPORTS) expect(GROUPS).toContain(r.group);
    expect(new Set(REPORTS.map((r) => r.key)).size).toBe(REPORTS.length);
  });

  it("uses Rigo's report names", () => {
    const names = REPORTS.map((r) => r.title);
    expect(names).toContain('Tax Deposit Report');
    expect(names).toContain('Retirement Fund Deposit');
    expect(names).toContain('Annual Tax Calculation');
    expect(names).toContain('Pay Grouping and Backdated Changes');
  });

  it('finds reports by title, description or keyword', () => {
    expect(searchReports('e-tds').map((r) => r.key)).toEqual(['tax-deposit']);
    expect(searchReports('BACKDATED').map((r) => r.key)).toEqual(['backdated-changes']);
    expect(searchReports('')).toBe(REPORTS);
  });
});

describe('period pickers', () => {
  it('offer only the processed months and the fiscal years with locked payslips', () => {
    expect(monthOptions(periods).map((o) => o.label)).toEqual(['Ashwin 2083', 'Bhadra 2083', 'Ashadh 2083']);
    expect(fyOptions(periods)).toEqual([
      { value: '2083', label: 'FY 2083/84' },
      { value: '2082', label: 'FY 2082/83' },
    ]);
    expect(monthOptions(null)).toEqual([]);
  });

  it('default to the latest locked month and the newest fiscal year', () => {
    expect(pickMonth('', periods)).toEqual({ year: 2083, month: 6 });
    expect(pickMonth('2083-5', periods)).toEqual({ year: 2083, month: 5 });
    // A month that was never processed falls back to the latest one.
    expect(pickMonth('2083-7', periods)).toEqual({ year: 2083, month: 6 });
    expect(pickMonth('', { months: [], latest: null })).toBeNull();
    expect(pickFy('', periods)).toBe(2083);
    expect(pickFy('2082', periods)).toBe(2082);
    expect(pickFy('2079', periods)).toBe(2083);
    expect(pickFy('', { fiscalYears: [] })).toBeNull();
  });

  it("lists a month's locked runs", () => {
    expect(runsOf(periods, { year: 2083, month: 5 }).map((r) => r.id)).toEqual(['r5', 'b5']);
    expect(runsOf(periods, null)).toEqual([]);
    expect(parseMonth('2083-12')).toEqual({ year: 2083, month: 12 });
    expect(parseMonth('nope')).toBeNull();
  });
});

describe('shared filters', () => {
  const filters = { ...FILTER_DEFAULTS, branchId: 'b1', bank: 'NMB', population: 'retired', employeeId: 'e1' };

  it("send only the filters a report uses, leaving out empty and 'all'", () => {
    expect(reportQuery(filters, ['month', 'placement', 'group', 'employee'])).toEqual({
      branchId: 'b1',
      bank: 'NMB',
      population: 'retired',
      employeeId: 'e1',
    });
    expect(reportQuery(filters, ['fy', 'placement'])).toEqual({ branchId: 'b1', bank: 'NMB' });
    expect(reportQuery({ ...FILTER_DEFAULTS }, ['placement', 'group', 'employee'])).toEqual({});
    expect(reportQuery(filters, [])).toEqual({});
  });

  it('count the filters that narrow a report', () => {
    expect(activeFilterCount(filters, ['placement', 'group'])).toBe(3);
    expect(activeFilterCount(FILTER_DEFAULTS, ['placement', 'group', 'employee'])).toBe(0);
  });
});
