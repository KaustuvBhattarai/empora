import { fmtMoney } from './format';

/** An arrow that follows the sign of a change, so the direction never rests on colour alone. */
export function arrow(v) {
  const n = Number(v);
  if (!n) return '';
  return n > 0 ? '↑ ' : '↓ ';
}

const SCOPE_NEEDS = {
  employee: ['employeeId', 'an employee'],
  branch: ['branchId', 'a branch'],
  department: ['orgUnitId', 'a department'],
  level: ['jobLevel', 'a level'],
};

/** What a report's Scope still needs from the filters ("a branch"), or null when it has it (Organization needs none). */
export function scopeMissing(scope, filters) {
  const need = SCOPE_NEEDS[scope];
  return need && !filters?.[need[0]] ? need[1] : null;
}

/** Whether a pay-table column holds numbers (amounts, days, or the #Emp count). */
export const isNumeric = (col) => !!col.money || !!col.days || col.key === 'count';

/** Rows sorted by one column, numbers as numbers and text in natural order; `dir` 'asc' or 'desc'. */
export function sortRows(rows, col, dir) {
  const num = isNumeric(col);
  const key = (r) => (num ? Number(r[col.key] || 0) : String(r[col.key] ?? ''));
  const sorted = [...rows].sort((a, b) =>
    num ? key(a) - key(b) : key(a).localeCompare(key(b), undefined, { numeric: true, sensitivity: 'base' }),
  );
  return dir === 'desc' ? sorted.reverse() : sorted;
}

/**
 * One cell of a pay table: an amount (zero as "–", as Rigo shows it), a count, or a change with its arrow. A row's
 * `_kind` of 'pct' is a % change; 'change' is an amount change.
 */
export function payCell(col, row) {
  const v = row[col.key];
  if (!isNumeric(col)) return v ?? '';
  if (col.days) return v ?? '';
  if (v === '' || v === null || v === undefined) return '–';
  if (row._kind === 'pct') return `${arrow(v)}${Math.abs(Number(v)).toFixed(2)}%`;
  if (Number(v) === 0) return '–';
  const abs = String(Math.abs(Number(v)));
  const text = col.key === 'count' ? abs : fmtMoney(abs, { currency: false });
  const sign = Number(v) < 0 ? '−' : '';
  return row._kind === 'change' ? `${arrow(v)}${sign}${text}` : `${sign}${text}`;
}
