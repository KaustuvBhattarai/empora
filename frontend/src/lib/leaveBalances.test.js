import { describe, expect, it } from 'vitest';
import {
  changedClosings,
  encashmentSummary,
  exceptionAppliesTo,
  fmtDays,
  importProblems,
  invalidClosings,
  parseClosing,
  yearEndSplitText,
} from './leaveBalances';

describe('leave balances', () => {
  it('shows days without trailing zeros', () => {
    expect(fmtDays('10.000')).toBe('10');
    expect(fmtDays('5.500')).toBe('5.5');
    expect(fmtDays(0.25)).toBe('0.25');
    expect(fmtDays('-3.000')).toBe('-3');
    expect(fmtDays('-0.0001')).toBe('0');
    expect(fmtDays(null)).toBe('—');
    expect(fmtDays('abc')).toBe('—');
  });

  it('says what a pay run pays at the year end', () => {
    expect(encashmentSummary({ people: 1, days: '10.000' })).toBe('1 person, 10 days');
    expect(encashmentSummary({ people: 3, days: '1.000' })).toBe('3 people, 1 day');
    expect(encashmentSummary(null)).toBe('0 people, 0 days');
  });

  it('describes the split of a balance at the year end', () => {
    expect(yearEndSplitText({ carried: 90, encashed: 20, lapsed: 0.5 })).toBe('90 carried, 20 paid, 0.5 lapse');
    expect(yearEndSplitText({ carried: 10.5, encashed: 0, lapsed: 0 })).toBe('10.5 carried');
    expect(yearEndSplitText({ carried: 0, encashed: 0, lapsed: 0 })).toBe('Nothing to close');
  });

  it('reads a closing balance', () => {
    expect(parseClosing('12.5')).toBe(12.5);
    expect(parseClosing(' -3 ')).toBe(-3);
    expect(parseClosing('0.125')).toBe(0.125);
    expect(parseClosing('0.1255')).toBeNull();
    expect(parseClosing('12,5')).toBeNull();
    expect(parseClosing('')).toBeNull();
    expect(parseClosing('99999')).toBeNull();
  });

  it('sends only the closing balances that change', () => {
    const rows = [
      { employeeId: 'a', eom: '12.500' },
      { employeeId: 'b', eom: '0.000' },
      { employeeId: 'c', eom: '3.000' },
      { employeeId: 'd', eom: '1.000' },
    ];
    const edits = { a: '12.5', b: '1.5', c: 'x', d: '' };
    expect(changedClosings(rows, edits)).toEqual([{ employeeId: 'b', newEom: 1.5 }]);
    expect(invalidClosings(edits)).toEqual(['c']);
    expect(changedClosings(rows, {})).toEqual([]);
  });

  it('names who a sandwich exception is for', () => {
    expect(exceptionAppliesTo({ appliesTo: 'all' })).toBe('Everyone');
    expect(exceptionAppliesTo({ appliesTo: 'employee', nameEn: 'Sita Sharma', empCode: 'E001' })).toBe('Sita Sharma (E001)');
  });

  it('lists the rows of an import with problems', () => {
    const r = {
      rows: [
        { row: 2, errors: [] },
        { row: 3, errors: ['no employee has the code ZZZ', 'give the reason'] },
      ],
    };
    expect(importProblems(r)).toEqual([{ row: 3, text: 'no employee has the code ZZZ; give the reason' }]);
    expect(importProblems(null)).toEqual([]);
  });
});
