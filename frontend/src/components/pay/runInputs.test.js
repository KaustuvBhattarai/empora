import { describe, expect, it } from 'vitest';
import { cellChanged, gridRows } from './runInputs';

describe('inputs grid helpers', () => {
  it('saves a cell only when it changed', () => {
    expect(cellChanged(undefined, '')).toBe(false);
    expect(cellChanged('5000.00', '5000')).toBe(false);
    expect(cellChanged('5000.00', '5,500')).toBe(true);
    expect(cellChanged('5000.00', '')).toBe(true);
    expect(cellChanged(undefined, '100')).toBe(true);
  });

  it('filters the rows', () => {
    const rows = [
      { employeeId: 'a', name: 'Sita', empCode: 'E001', branch: 'Head office', cells: { BONUS: '1.00' } },
      { employeeId: 'b', name: 'Ram', empCode: 'E002', branch: 'Plant', cells: {} },
    ];
    expect(gridRows(rows, { onlyWith: true }).map((r) => r.employeeId)).toEqual(['a']);
    expect(gridRows(rows, { branch: 'Plant' }).map((r) => r.employeeId)).toEqual(['b']);
    expect(gridRows(rows, { search: 'e001' }).map((r) => r.employeeId)).toEqual(['a']);
  });
});
