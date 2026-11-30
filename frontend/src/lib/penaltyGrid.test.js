import { describe, expect, it } from 'vitest';
import { gridRows, isWholeMonth, periodProblem } from './penaltyGrid';

const dates = [{ date: '2026-08-17' }, { date: '2026-08-18' }, { date: '2026-08-19' }];

describe('late penalty day-by-day grid (AT-18)', () => {
  it('gives each person an In and an Out row with a cell per date', () => {
    const rows = gridRows(
      [
        {
          employeeId: 'a',
          name: 'Sita',
          empCode: 'E001',
          totalLate: 170,
          totalEarly: 5,
          days: [
            { date: '2026-08-17', in: 40, out: 0 },
            { date: '2026-08-19', in: 130, out: 5, inCut: true },
          ],
        },
        {
          employeeId: 'b',
          name: 'Ram',
          empCode: 'E002',
          totalLate: 0,
          totalEarly: 0,
          days: [{ date: '2026-08-18', in: 0, out: 0, noOut: true }],
        },
      ],
      dates,
    );
    expect(rows.map((r) => r.key)).toEqual(['a:In', 'a:Out', 'b:In', 'b:Out']);
    const text = (r) => r.cells.map((c) => c.text);
    expect(rows[0]).toMatchObject({ type: 'In', first: true, total: 170 });
    expect(text(rows[0])).toEqual([40, '', 130]);
    expect(rows[0].cells.map((c) => c.cut)).toEqual([false, false, true]);
    expect(rows[1]).toMatchObject({ type: 'Out', first: false, total: 5 });
    expect(text(rows[1])).toEqual(['', '', 5]);
    expect(text(rows[3])).toEqual(['', 'No out', '']);
  });

  it('copes with nothing', () => {
    expect(gridRows(undefined, dates)).toEqual([]);
    expect(gridRows([{ employeeId: 'a', days: [] }], undefined)[0].cells).toEqual([]);
  });

  it('tells a whole month from a custom period', () => {
    const p = { from: '2026-08-17', to: '2026-09-16', monthStart: '2026-08-17', monthEnd: '2026-09-16' };
    expect(isWholeMonth(p)).toBe(true);
    expect(isWholeMonth({ ...p, from: '2026-08-20' })).toBe(false);
    expect(isWholeMonth(null)).toBe(false);
  });

  it('checks a custom period', () => {
    expect(periodProblem('2026-08-17', '2026-09-16')).toBe('');
    expect(periodProblem('2026-09-17', '2026-09-16')).toMatch(/end on or after/);
    expect(periodProblem('2026-08-01', '2026-10-05')).toMatch(/62 days/);
    expect(periodProblem('', '2026-09-16')).toMatch(/both/);
  });
});
