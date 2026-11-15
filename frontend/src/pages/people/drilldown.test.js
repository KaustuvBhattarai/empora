import { describe, expect, it } from 'vitest';
import { bsMonthOf, dateRangeText, employeesLink } from './drilldown';

describe('employeesLink', () => {
  it('opens everyone (status=all) with the filters, leaving out empty ones', () => {
    expect(employeesLink({ activeOn: '2026-08-16', branchId: '', orgUnitId: 'u1' })).toBe(
      '/employees?status=all&activeOn=2026-08-16&orgUnitId=u1',
    );
  });

  it('carries the department-only switch as true', () => {
    expect(employeesLink({ orgUnitId: 'u1', orgUnitOnly: true })).toBe('/employees?status=all&orgUnitId=u1&orgUnitOnly=true');
  });
});

describe('bsMonthOf', () => {
  it('gives the AD bounds and the name of the BS month a date falls in', () => {
    expect(bsMonthOf('2026-07-20')).toEqual({ startAd: '2026-07-17', endAd: '2026-08-16', label: 'Shrawan 2083' });
  });

  it('is null without a date or outside the calendar', () => {
    expect(bsMonthOf('')).toBeNull();
    expect(bsMonthOf('1800-01-01')).toBeNull();
  });
});

describe('dateRangeText', () => {
  it('names a whole BS month', () => {
    expect(dateRangeText('2026-07-17', '2026-08-16')).toBe('in Shrawan 2083');
  });

  it('writes other ranges in BS dates', () => {
    expect(dateRangeText('2026-07-20', '2026-08-01')).toBe('4 Shrawan 2083 to 16 Shrawan 2083');
    expect(dateRangeText('2026-07-20', '2026-07-20')).toBe('on 4 Shrawan 2083');
    expect(dateRangeText('2026-07-20', '')).toBe('from 4 Shrawan 2083');
    expect(dateRangeText('', '2026-07-20')).toBe('until 4 Shrawan 2083');
    expect(dateRangeText('', '')).toBe('');
  });
});
