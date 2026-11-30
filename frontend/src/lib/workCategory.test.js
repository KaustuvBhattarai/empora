import { describe, expect, it } from 'vitest';
import { dualDate } from './format';
import { periodLabel, workCategoryQuery } from './workCategory';

describe('periodLabel', () => {
  it('shows both ends in BS', () => {
    expect(periodLabel('2026-01-01', '2026-11-19')).toBe(`${dualDate('2026-01-01').bsLong} to ${dualDate('2026-11-19').bsLong}`);
  });
  it('says From for the running period, Until without a start, Always with neither', () => {
    expect(periodLabel('2026-11-20', null)).toBe(`From ${dualDate('2026-11-20').bsLong}`);
    expect(periodLabel(null, '2026-11-19')).toBe(`Until ${dualDate('2026-11-19').bsLong}`);
    expect(periodLabel(null, null)).toBe('Always');
  });
});

describe('workCategoryQuery', () => {
  it('keeps only the filters that are set', () => {
    expect(workCategoryQuery({ branchId: 'b1', orgUnitId: null, employeeId: '' })).toEqual({ branchId: 'b1' });
    expect(workCategoryQuery({ employeeId: 'e1', history: true })).toEqual({ employeeId: 'e1', history: 'true' });
    expect(workCategoryQuery()).toEqual({});
  });
});
