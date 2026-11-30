import { fmtMoney } from './format';

/** An arrow that follows the sign of a change, so the direction never rests on colour alone. */
export function arrow(v) {
  const n = Number(v);
  if (!n) return '';
  return n > 0 ? '↑ ' : '↓ ';
}

/** Whether a pay-table column holds numbers (amounts, or the #Emp count). */
export const isNumeric = (col) => !!col.money || col.key === 'count';

/**
 * One cell of a pay table: an amount (zero as "–", as Rigo shows it), a count, or a change with its arrow. A row's
 * `_kind` of 'pct' is a % change; 'change' is an amount change.
 */
export function payCell(col, row) {
  const v = row[col.key];
  if (!isNumeric(col)) return v ?? '';
  if (v === '' || v === null || v === undefined) return '–';
  if (row._kind === 'pct') return `${arrow(v)}${Math.abs(Number(v)).toFixed(2)}%`;
  if (Number(v) === 0) return '–';
  const abs = String(Math.abs(Number(v)));
  const text = col.key === 'count' ? abs : fmtMoney(abs, { currency: false });
  const sign = Number(v) < 0 ? '−' : '';
  return row._kind === 'change' ? `${arrow(v)}${sign}${text}` : `${sign}${text}`;
}
