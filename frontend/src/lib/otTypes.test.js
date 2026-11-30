import { describe, expect, it } from 'vitest';
import { codeFromName, initiatedBy, otFilters, resultSummary, timeRange, timeSpan, typeOption } from './otTypes';

describe('overtime types, times and assign (AT-17)', () => {
  it('counts the minutes from the start to the end, past midnight too', () => {
    expect(timeSpan('18:00', '20:00')).toBe(120);
    expect(timeSpan('22:30', '00:30')).toBe(120);
    expect(timeSpan('18:00', '18:00')).toBe(0);
    expect(timeSpan('', '20:00')).toBe(0);
    expect(timeSpan(null, undefined)).toBe(0);
  });
  it('shows times, the type and who started it', () => {
    expect(timeRange('18:00:00', '20:00:00')).toBe('18:00 to 20:00');
    expect(timeRange(null, null)).toBe('');
    expect(initiatedBy({ assigned: true })).toBe('Admin');
    expect(initiatedBy({ assigned: false })).toBe('Request');
    expect(typeOption({ id: 'a', name: 'Festival Overtime', multiplier: 2 })).toEqual({ value: 'a', label: 'Festival Overtime (× 2)' });
  });
  it('sends only the filters set', () => {
    expect(otFilters({ type: 't', employee: '', branch: 'b', unit: null })).toEqual({ otTypeId: 't', branchId: 'b' });
    expect(otFilters({})).toEqual({});
  });
  it('summarises per-person results', () => {
    const r = resultSummary(
      [
        { employeeId: '1', id: 'x' },
        { employeeId: '2', error: 'not eligible' },
      ],
      (id) => (id === '2' ? 'Ram' : 'Sita'),
    );
    expect(r).toEqual({ done: 1, refused: ['Ram: not eligible'] });
  });
  it('makes the code as the server does', () => {
    expect(codeFromName('Festival Overtime')).toBe('FESTIVAL_OVERTIME');
    expect(codeFromName('2nd shift')).toBe('OT_2ND_SHIFT');
    expect(codeFromName('  ')).toBe('');
  });
});
