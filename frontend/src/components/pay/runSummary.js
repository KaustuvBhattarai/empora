/** Helpers for the approver's Pay Summary (PP-10): plain numbers, a minus sign for negatives, blanks when unknown. */
import { groupDigits } from '../../lib/format';

/** "1,23,456.78", "-500.00"; blank for null. */
export function plainAmount(v) {
  if (v === null || v === undefined || v === '') return '';
  const n = Number(v);
  const [i, f] = Math.abs(n).toFixed(2).split('.');
  return `${n < 0 ? '-' : ''}${groupDigits(i)}.${f}`;
}

/** "12.50%", "-3.00%"; blank when last month was zero. */
export function plainPercent(v) {
  if (v === null || v === undefined) return '';
  return `${Number(v).toFixed(2)}%`;
}
