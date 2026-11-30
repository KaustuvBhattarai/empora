/** Helpers for the pay run's review table (PP-7). */

export const REVIEW_VIEWS = [
  { value: 'total', label: 'Total' },
  { value: 'regular', label: 'Regular' },
  { value: 'adjusted', label: 'Adjustments' },
  { value: 'arrears', label: 'Arrears' },
  { value: 'structure', label: 'Structure' },
];

/** The query for a view: the filters that are set, the view and the flag picked from Warnings. */
export function reviewParams(filters, view, flag) {
  const out = { view };
  for (const [k, v] of Object.entries(filters ?? {})) {
    if (v && !(k === 'population' && v === 'all')) out[k] = v;
  }
  if (flag) out.flag = flag;
  return out;
}

/** "+4%", "−12%" or "New" against the previous run's net. */
export function varianceText(v) {
  if (!v || v.previousNet === null || v.previousNet === undefined) return 'New';
  const prev = Number(v.previousNet);
  if (!prev) return '–';
  const p = Math.round(((Number(v.net) - prev) / prev) * 100);
  return `${p >= 0 ? '+' : '−'}${Math.abs(p)}%`;
}

/** The calculation's heads, earnings first; a head with nothing in any column is left out. */
export function calcRows(heads) {
  const keys = ['full', 'unpaid', 'penalty', 'adjustment', 'arrears', 'net'];
  return (heads ?? [])
    .filter((h) => keys.some((k) => Number(h[k])))
    .sort((a, b) => (a.type === b.type ? 0 : a.type === 'earning' ? -1 : 1));
}

/** Whether Full − Unpaid − Penalty + Adjustment + Arrears equals Net for a head (to the paisa). */
export function headAddsUp(h) {
  const n = (k) => Math.round(Number(h[k]) * 100);
  return n('full') - n('unpaid') - n('penalty') + n('adjustment') + n('arrears') === n('net');
}
