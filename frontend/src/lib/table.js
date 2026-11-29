/**
 * The pure parts of the shared table (UX-008), apart from React so they can be unit-tested: sorting, paging, the
 * "1–50 of 6,029" line and CSV text. components/DataTable.jsx uses them.
 */

const collator = new Intl.Collator('en', { numeric: true, sensitivity: 'base' });

const blank = (v) => v === null || v === undefined || v === '' || (typeof v === 'number' && Number.isNaN(v));

/** Compare two cell values: numbers and dates by value, text in dictionary order ("E2" before "E10"). */
export function compareValues(a, b) {
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  if (a instanceof Date && b instanceof Date) return a.getTime() - b.getTime();
  if (typeof a === 'boolean' && typeof b === 'boolean') return Number(a) - Number(b);
  return collator.compare(String(a), String(b));
}

/**
 * The rows in the order of one column (`valueOf(row)`), ascending or descending. Empty values go last either way, and
 * rows with equal values keep their order, so a second click never shuffles them.
 */
export function sortRows(rows, valueOf, dir = 'asc') {
  const sign = dir === 'desc' ? -1 : 1;
  return rows
    .map((row, i) => ({ row, i, v: valueOf(row) }))
    .sort((x, y) => {
      const ex = blank(x.v);
      const ey = blank(y.v);
      if (ex || ey) return ex === ey ? x.i - y.i : ex ? 1 : -1;
      return sign * compareValues(x.v, y.v) || x.i - y.i;
    })
    .map((x) => x.row);
}

/** How many pages `total` rows make at `size` a page (at least 1). */
export function pageCount(total, size) {
  return Math.max(1, Math.ceil(total / Math.max(1, size)));
}

/** The rows of one page (1-based); a page past the end gives the last one. */
export function pageOf(rows, page, size) {
  const p = Math.min(Math.max(1, page), pageCount(rows.length, size));
  return rows.slice((p - 1) * size, p * size);
}

const count = (n) => n.toLocaleString('en-US');

const CONTROL_LABELS = { first: 'First page', previous: 'Previous page', next: 'Next page', last: 'Last page' };

/** Names for Mantine Pagination's page and arrow buttons (its arrows have none): spread onto <Pagination>. */
export function pagerLabels(current) {
  return {
    getItemProps: (p) => ({ 'aria-label': `Page ${p}`, 'aria-current': p === current ? 'page' : undefined }),
    getControlProps: (control) => ({ 'aria-label': CONTROL_LABELS[control] }),
  };
}

/** "1–50 of 6,029" for the rows on a page; "No rows" for none. */
export function rangeLabel(page, size, total) {
  if (!total) return 'No rows';
  const p = Math.min(Math.max(1, page), pageCount(total, size));
  const from = (p - 1) * size + 1;
  const to = Math.min(p * size, total);
  return `${count(from)}–${count(to)} of ${count(total)}`;
}

const NUMBER = /^-?\d+(\.\d+)?$/;
const TRIGGERS = new Set(['=', '+', '-', '@']);

/**
 * One CSV cell. A text cell a spreadsheet could read as a formula (a leading tab or line break, or = + - @ as the first
 * character after blanks, also in full-width form) gets an apostrophe, as the server's exports do; plain numbers stay.
 */
export function csvCell(value) {
  if (blank(value)) return '';
  let s = typeof value === 'boolean' ? (value ? 'Yes' : 'No') : String(value);
  const head = s.trimStart();
  const formula = /^[\t\r\n]/.test(s) || (head !== '' && TRIGGERS.has(head[0].normalize('NFKC')[0]));
  if (formula && !NUMBER.test(s)) s = `'${s}`;
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

/** CSV text for Excel: a byte order mark (so Devanagari opens correctly), a header line and CRLF line ends. */
export function csvText(headers, rows) {
  const lines = [headers.map(csvCell).join(','), ...rows.map((r) => r.map(csvCell).join(','))];
  return `\ufeff${lines.join('\r\n')}\r\n`;
}

/** Save text as a file through the browser's download. */
export function saveText(filename, text, type = 'text/csv;charset=utf-8') {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
