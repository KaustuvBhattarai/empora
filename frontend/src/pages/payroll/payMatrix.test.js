import { describe, expect, it } from 'vitest';
import { cellKey, cellsOf, gridOf, versionLabel, withAxis } from './payMatrix';

describe('pay matrix grid', () => {
  const v = {
    validFrom: '2026-07-17',
    inForce: true,
    levels: ['1', '2'],
    grades: ['A'],
    cells: [
      { level: '1', grade: 'A', amount: '30000.00' },
      { level: '2', grade: 'A', amount: '35000.00' },
    ],
  };

  it('reads a version and gives back its cells', () => {
    const g = gridOf(v);
    expect(g.cells[cellKey('2', 'A')]).toBe('35000.00');
    expect(cellsOf(g)).toEqual(v.cells);
  });

  it('adds levels and grades in natural order, once', () => {
    let g = withAxis(gridOf(v), 'levels', '10');
    g = withAxis(g, 'levels', ' 3 ');
    g = withAxis(g, 'levels', '2');
    expect(g.levels).toEqual(['1', '2', '3', '10']);
    g = withAxis(g, 'grades', 'B');
    g.cells[cellKey('3', 'B')] = '40000';
    expect(cellsOf(g).map((c) => `${c.level}${c.grade}`)).toEqual(['1A', '2A', '3B']);
  });

  it('labels versions', () => {
    expect(versionLabel(v)).toBe('From 2026-07-17 (in force)');
    expect(versionLabel({ validFrom: '2027-07-17', upcoming: true })).toBe('From 2027-07-17 (upcoming)');
  });
});
