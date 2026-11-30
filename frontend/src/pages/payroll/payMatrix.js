/** The defined pay matrix grid (PS-25): levels down, grades across, one amount a cell. */

const natural = (a, b) => {
  const na = Number(a);
  const nb = Number(b);
  if (!Number.isNaN(na) && !Number.isNaN(nb)) return na - nb;
  return String(a).localeCompare(String(b));
};

export const cellKey = (level, grade) => `${level}\u0000${grade}`;

/** An editable grid from a version (or an empty one). */
export function gridOf(version) {
  const cells = {};
  for (const c of version?.cells ?? []) cells[cellKey(c.level, c.grade)] = c.amount;
  return { levels: [...(version?.levels ?? [])], grades: [...(version?.grades ?? [])], cells };
}

/** Adds a level or grade once, kept in natural order (numbers by value). */
export function withAxis(grid, axis, value) {
  const v = String(value ?? '').trim();
  if (!v || grid[axis].includes(v)) return grid;
  return { ...grid, [axis]: [...grid[axis], v].sort(natural) };
}

/** The cells the API takes: every filled cell of the grid's levels and grades. */
export function cellsOf(grid) {
  const out = [];
  for (const level of grid.levels)
    for (const grade of grid.grades) {
      const amount = grid.cells[cellKey(level, grade)];
      if (amount !== undefined && amount !== null && amount !== '') out.push({ level, grade, amount: String(amount) });
    }
  return out;
}

export const versionLabel = (v, fmt) =>
  `From ${fmt ? fmt(v.validFrom) : v.validFrom}${v.inForce ? ' (in force)' : v.upcoming ? ' (upcoming)' : ''}`;
