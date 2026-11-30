import { describe, expect, it } from 'vitest';
import { arrow, isNumeric, payCell, scopeMissing, sortRows } from './payTable';

const money = { key: 'net', money: true };
const count = { key: 'count' };
const text = { key: 'group' };

describe('sorting a pay table', () => {
  const rows = [
    { name: 'Sita', days: '2.5', deduction: '1200.00' },
    { name: 'ram', days: '10', deduction: '900.00' },
    { name: 'Hari', days: '1', deduction: '' },
  ];
  it('sorts numbers as numbers and text naturally, either way', () => {
    expect(sortRows(rows, { key: 'days', days: true }, 'asc').map((r) => r.days)).toEqual(['1', '2.5', '10']);
    expect(sortRows(rows, { key: 'deduction', money: true }, 'desc').map((r) => r.name)).toEqual(['Sita', 'ram', 'Hari']);
    expect(sortRows(rows, { key: 'name' }, 'asc').map((r) => r.name)).toEqual(['Hari', 'ram', 'Sita']);
    expect(rows[0].name).toBe('Sita');
  });
  it('shows days as they are', () => {
    expect(payCell({ key: 'days', days: true }, { days: '0' })).toBe('0');
    expect(isNumeric({ key: 'days', days: true })).toBe(true);
  });
});

describe('report scopes', () => {
  it('name what a scope still needs from the filters', () => {
    expect(scopeMissing('employee', {})).toBe('an employee');
    expect(scopeMissing('employee', { employeeId: 'e1' })).toBeNull();
    expect(scopeMissing('branch', { orgUnitId: 'd1' })).toBe('a branch');
    expect(scopeMissing('level', { jobLevel: 'L4' })).toBeNull();
    expect(scopeMissing('organization', {})).toBeNull();
  });
});

describe('pay table cells', () => {
  it('show amounts, a zero as a dash, and text as it is', () => {
    expect(payCell(money, { net: '1234.50' })).toBe('1,234.50');
    expect(payCell(money, { net: '0.00' })).toBe('–');
    expect(payCell(money, { net: '' })).toBe('–');
    expect(payCell(money, { net: '-25.00' })).toBe('−25.00');
    expect(payCell(count, { count: 3 })).toBe('3');
    expect(payCell(text, { group: 'Factory' })).toBe('Factory');
    expect(payCell(text, {})).toBe('');
    expect(isNumeric(money) && isNumeric(count) && !isNumeric(text)).toBe(true);
  });

  it('give every change an arrow that follows its sign', () => {
    expect(payCell(money, { _kind: 'change', net: '6000.00' })).toBe('↑ 6,000.00');
    expect(payCell(money, { _kind: 'change', net: '-1200.00' })).toBe('↓ −1,200.00');
    expect(payCell(money, { _kind: 'pct', net: '9.09' })).toBe('↑ 9.09%');
    expect(payCell(money, { _kind: 'pct', net: '-50.00' })).toBe('↓ 50.00%');
    expect(payCell(money, { _kind: 'pct', net: '' })).toBe('–');
    expect(payCell(count, { _kind: 'change', count: -1 })).toBe('↓ −1');
    expect(arrow(0)).toBe('');
  });
});
