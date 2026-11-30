/**
 * The record and document checklists (RigoHR's Employee Personal Records and Additional Documents): which check
 * columns show, and what a reminder did. The server sends every check as a column and lists them in `checks`
 * ({ key, label, counted }); the "Checks" picker shows some of them, the counted ones (or the required documents) at
 * first.
 */

/** The check columns shown at first: the counted checks, or every document category when none is required. */
export function defaultShown(checks = []) {
  const counted = checks.filter((c) => c.counted).map((c) => c.key);
  return counted.length ? counted : checks.map((c) => c.key);
}

/** The columns to draw: everything that is not a check, and the checks picked. */
export function visibleColumns(columns = [], checks = [], shown = []) {
  const all = new Set(checks.map((c) => c.key));
  const on = new Set(shown);
  return columns.filter((c) => !all.has(c.key) || on.has(c.key));
}

const people = (n) => `${n} ${n === 1 ? 'person' : 'people'}`;

/** What a reminder did, in one line: "Reminded 2 people. 1 skipped: reminded in the last 20 hours." */
export function remindSummary(r) {
  const parts = [r.reminded ? `Reminded ${people(r.reminded)}.` : 'Nobody was reminded.'];
  const why = [
    [r.recent, 'reminded in the last 20 hours'],
    [r.complete, 'nothing missing'],
    [r.noAccount, 'no sign-in account'],
  ].filter(([n]) => n > 0);
  if (why.length) parts.push(`${r.skipped} skipped: ${why.map(([n, w]) => (why.length > 1 ? `${n} ${w}` : w)).join(', ')}.`);
  return parts.join(' ');
}
