import { describe, expect, it } from 'vitest';
import { plainAmount, plainPercent } from './runSummary';

describe('pay summary helpers', () => {
  it('writes plain amounts with a minus sign', () => {
    expect(plainAmount('123456.78')).toBe('1,23,456.78');
    expect(plainAmount('-500')).toBe('-500.00');
    expect(plainAmount(null)).toBe('');
  });

  it('leaves the percentage blank when last month was zero', () => {
    expect(plainPercent(null)).toBe('');
    expect(plainPercent('12.5')).toBe('12.50%');
    expect(plainPercent('-3')).toBe('-3.00%');
  });
});
