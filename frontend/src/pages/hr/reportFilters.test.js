import { describe, expect, it } from 'vitest';
import { repeatQuery } from '../../api/catalog';
import { findPerson, opsFor, valueControl, valueForOp } from './reportFilters';

describe('report filters', () => {
  it('offers "is any of" and "is none of" only on columns with a pick list', () => {
    expect(opsFor({ type: 'text', options: true })).toEqual(expect.arrayContaining(['in', 'not_in', 'contains', 'starts']));
    expect(opsFor({ type: 'text', options: false })).toEqual(['eq', 'neq', 'contains', 'starts', 'empty', 'not_empty']);
    expect(opsFor({ type: 'number' })).not.toContain('in');
    expect(opsFor({ type: 'bool' })).toEqual(['eq', 'neq']);
  });

  it('picks the value control and keeps the value across conditions', () => {
    const branch = { type: 'text', options: true };
    expect(valueControl(branch, 'eq')).toBe('single');
    expect(valueControl(branch, 'not_in')).toBe('multi');
    expect(valueControl(branch, 'contains')).toBe('text');
    expect(valueControl({ type: 'text' }, 'eq')).toBe('text');
    expect(valueControl({ type: 'date' }, 'empty')).toBe('none');
    expect(valueForOp('in', 'Factory')).toEqual(['Factory']);
    expect(valueForOp('in', '')).toEqual([]);
    expect(valueForOp('eq', ['Factory', 'Office'])).toBe('Factory');
    expect(valueForOp('eq', [])).toBe('');
  });

  it('finds a person by code or name in the loaded rows', () => {
    const rows = [
      { emp_code: 'E001', name: 'Sita Sharma' },
      { emp_code: 'E002', employee: 'Ram Thapa' },
    ];
    expect(findPerson(rows, ' ram ')).toEqual([rows[1]]);
    expect(findPerson(rows, 'e001')).toEqual([rows[0]]);
    expect(findPerson(rows, '')).toBe(rows);
  });

  it('repeats a key for each chosen value in the query string', () => {
    expect(repeatQuery({ jobLevel: ['Officer', 'Mid Level'], branchId: 'b1', status: '', x: null })).toBe(
      'jobLevel=Officer&jobLevel=Mid+Level&branchId=b1',
    );
  });
});
