import { describe, expect, it } from 'vitest';
import { MAX_DAYS, periodDays, periodProblem, shortExcess, splitGrid, thisBsMonthSoFar } from './attendanceSummary';

describe('attendance summary period', () => {
  it('counts both ends', () => {
    expect(periodDays('2026-09-20', '2026-09-26')).toBe(7);
    expect(periodDays('2026-09-26', '2026-09-20')).toBe(0);
    expect(periodDays(null, '2026-09-20')).toBe(0);
  });

  it('refuses more than 92 days, like the server', () => {
    expect(periodProblem('2026-01-01', '2026-04-02')).toBeNull(); // 92 days
    expect(periodProblem('2026-01-01', '2026-04-03')).toMatch(String(MAX_DAYS));
    expect(periodProblem('2026-09-26', '2026-09-20')).toMatch('before');
    expect(periodProblem('', '2026-09-20')).toMatch('Choose');
  });

  it('starts on the first day of the Nepali month', () => {
    // 2026-09-21 is 2083-06-05, so the month began on 2026-09-17.
    expect(thisBsMonthSoFar('2026-09-21')).toEqual({ from: '2026-09-17', to: '2026-09-21' });
  });
});

describe('grid and totals', () => {
  it('puts head-count rows apart', () => {
    const { heads, people } = splitGrid([
      { kind: 'headcount', name_en: 'Present' },
      { kind: 'employee', emp_code: 'E001' },
    ]);
    expect(heads.map((r) => r.name_en)).toEqual(['Present']);
    expect(people.map((r) => r.emp_code)).toEqual(['E001']);
    expect(splitGrid(undefined)).toEqual({ heads: [], people: [] });
  });

  it('writes short or excess as a number and a word', () => {
    expect(shortExcess('-5.08', 'short')).toBe('5.08 short');
    expect(shortExcess('1.25', 'excess')).toBe('1.25 excess');
    expect(shortExcess('0.00', '')).toBe('0.00');
  });
});
