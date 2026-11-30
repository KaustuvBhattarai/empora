/** Helpers for the pay run's inputs grid (PP-8). */

/** Whether a cell's text differs from its saved value (blank and 0.00 both mean "no input"). */
export function cellChanged(saved, text) {
  const t = String(text ?? '').trim();
  const s = saved ?? '';
  if (t === '' && s === '') return false;
  if (t === '' || s === '') return true;
  return Number(t.replace(/,/g, '')) !== Number(s);
}

/** The grid's rows after the search, branch and "only rows with inputs" filters. */
export function gridRows(rows, { onlyWith = false, search = '', branch = null } = {}) {
  const s = search.trim().toLowerCase();
  return rows.filter(
    (r) =>
      (!onlyWith || Object.keys(r.cells ?? {}).length > 0) &&
      (!branch || r.branch === branch) &&
      (!s || `${r.name ?? ''} ${r.empCode ?? ''}`.toLowerCase().includes(s)),
  );
}
