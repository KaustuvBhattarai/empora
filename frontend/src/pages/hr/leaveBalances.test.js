import { describe, expect, it } from 'vitest';
import { leaveYearOf, leaveYearOptions, plainDays } from './leaveBalances';

describe('current leave balances', () => {
  it('writes days plainly, to three places and no more', () => {
    expect(plainDays(12)).toBe('12');
    expect(plainDays('1.500')).toBe('1.5');
    expect(plainDays(0.125)).toBe('0.125');
    expect(plainDays(0.01000000000000001)).toBe('0.01');
    expect(plainDays(null)).toBe('0');
    expect(plainDays(-3)).toBe('-3');
  });

  it('names the leave year by the BS year it starts in (Shrawan to Ashadh)', () => {
    expect(leaveYearOf({ year: 2083, month: 8, day: 14 })).toBe(2083);
    expect(leaveYearOf({ year: 2083, month: 4, day: 1 })).toBe(2083);
    expect(leaveYearOf({ year: 2083, month: 3, day: 31 })).toBe(2082);
    expect(leaveYearOf(null)).toBeNull();
  });

  it('offers this leave year and the five before it, newest first', () => {
    const o = leaveYearOptions(2083);
    expect(o).toHaveLength(6);
    expect(o[0]).toEqual({ value: '2083', label: '2083/84' });
    expect(o[5]).toEqual({ value: '2078', label: '2078/79' });
  });
});
