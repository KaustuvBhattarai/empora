/**
 * Summaries in the report builder (RigoHR's Employee Count): what the "Summarise" section sends, and the chart of a
 * summary result. The server returns the table (groups, subtotal rows and the grand total, `rowKind` on each row);
 * the chart reads the same rows, so it always shows the numbers of the table.
 */

export const MEASURES = [
  { value: 'count', label: 'Count' },
  { value: 'sum', label: 'Sum of' },
  { value: 'avg', label: 'Average of' },
];

/** The definition with its summary changed; a summary without a first column is no summary. */
export function withSummary(def, patch) {
  const s = { rows: [], pivot: null, measure: 'count', of: null, ...(def.summary ?? {}), ...patch };
  if (!s.rows[0]) return { ...def, summary: null };
  const rows = s.rows.filter(Boolean);
  return {
    ...def,
    summary: {
      rows: [...new Set(rows)].slice(0, 2),
      pivot: s.pivot && !rows.includes(s.pivot) ? s.pivot : null,
      measure: s.measure ?? 'count',
      of: s.measure && s.measure !== 'count' ? s.of : null,
    },
  };
}

/** The rows the chart shows: one per first-level group (its subtotal when there is a second level). */
function firstLevel(result) {
  const two = result.rows.some((r) => r.rowKind === 'subtotal');
  return result.rows.filter((r) => r.rowKind === (two ? 'subtotal' : 'group'));
}

/**
 * The chart of a summary: with a pivot, stacked columns per first-level group, one series per pivot value; without,
 * horizontal bars of each group's total. `table` is the same numbers for the chart's table view.
 */
export function summaryChart(result) {
  const groupKey = result.columns[0].key;
  const pivots = result.columns.filter((c) => /^p\d+$/.test(c.key));
  const rows = firstLevel(result);
  const labels = rows.map((r) => String(r[groupKey]));
  const valueCols = pivots.length ? pivots : result.columns.filter((c) => c.key === 'total');
  return {
    kind: pivots.length ? 'columns' : 'bars',
    labels,
    series: pivots.map((c) => ({ key: c.key, label: c.header, values: rows.map((r) => r[c.key] ?? 0) })),
    bars: rows.map((r, i) => ({ label: labels[i], value: r.total ?? 0 })),
    table: {
      columns: [result.columns[0].header, ...valueCols.map((c) => c.header), ...(pivots.length ? ['Total'] : [])],
      rows: rows.map((r, i) => [labels[i], ...valueCols.map((c) => r[c.key] ?? null), ...(pivots.length ? [r.total ?? null] : [])]),
    },
  };
}

/** "Count people by Branch, then by Level, split by Gender": the summary in words, for the result's header. */
export function summaryText(result, noun) {
  const s = result.summary;
  if (!s) return '';
  const what = s.measure === 'Count' ? `Count of ${noun}` : s.measure;
  return `${what} by ${s.rows.join(', then by ')}${s.pivot ? `, split by ${s.pivot}` : ''}`;
}
