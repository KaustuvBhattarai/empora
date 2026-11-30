import { describe, expect, it } from 'vitest';
import { calcRows, headAddsUp, reviewParams, varianceText } from './runReview';

describe('run review helpers', () => {
  it('sends only the filters that are set', () => {
    expect(reviewParams({ branchId: 'b1', orgUnitId: '', population: 'all' }, 'regular', '')).toEqual({ view: 'regular', branchId: 'b1' });
    expect(reviewParams({ population: 'retired' }, 'total', 'LastMonth')).toEqual({
      view: 'total',
      population: 'retired',
      flag: 'LastMonth',
    });
  });

  it('shows the change against last run', () => {
    expect(varianceText(undefined)).toBe('New');
    expect(varianceText({ previousNet: null, net: '10' })).toBe('New');
    expect(varianceText({ previousNet: '100', net: '112' })).toBe('+12%');
    expect(varianceText({ previousNet: '100', net: '90' })).toBe('−10%');
  });

  it('lists earnings before deductions and drops empty heads', () => {
    const heads = [
      { code: 'SSF_EE', type: 'deduction', full: '4400.00', unpaid: '0', penalty: '0', adjustment: '0', arrears: '0', net: '4400.00' },
      { code: 'BASIC', type: 'earning', full: '40000.00', unpaid: '0', penalty: '0', adjustment: '0', arrears: '0', net: '40000.00' },
      { code: 'X', type: 'earning', full: '0', unpaid: '0', penalty: '0', adjustment: '0', arrears: '0', net: '0' },
    ];
    expect(calcRows(heads).map((h) => h.code)).toEqual(['BASIC', 'SSF_EE']);
  });

  it('checks that a head adds up', () => {
    expect(
      headAddsUp({ full: '40000.00', unpaid: '3870.97', penalty: '1290.32', adjustment: '500.00', arrears: '0', net: '35338.71' }),
    ).toBe(true);
    expect(headAddsUp({ full: '100', unpaid: '0', penalty: '0', adjustment: '0', arrears: '0', net: '99' })).toBe(false);
  });
});
