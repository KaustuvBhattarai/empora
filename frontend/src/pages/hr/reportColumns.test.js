import { describe, expect, it } from 'vitest';
import { groupedColumns } from './reportColumns';

describe('builder columns', () => {
  it('lists the columns under their groups, in the order the server sends them', () => {
    const cols = [
      { key: 'emp_code', label: 'Emp code', group: 'Who' },
      { key: 'department', label: 'Department', group: 'Placement' },
      { key: 'name', label: 'Name', group: 'Who' },
      { key: 'province', label: 'Permanent province', group: 'Permanent address' },
      { key: 'x', label: 'X' },
    ];
    expect(groupedColumns(cols)).toEqual([
      {
        group: 'Who',
        items: [
          { value: 'emp_code', label: 'Emp code' },
          { value: 'name', label: 'Name' },
        ],
      },
      { group: 'Placement', items: [{ value: 'department', label: 'Department' }] },
      { group: 'Permanent address', items: [{ value: 'province', label: 'Permanent province' }] },
      { group: 'Columns', items: [{ value: 'x', label: 'X' }] },
    ]);
    expect(groupedColumns(undefined)).toEqual([]);
  });
});
