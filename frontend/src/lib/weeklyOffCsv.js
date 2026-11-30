/** Weekly off weekdays: 0 = Sunday ... 6 = Saturday, as the server holds them. */
export const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

export function dayNames(days) {
  return days?.length ? days.map((d) => WEEKDAYS[d]).join(', ') : 'None';
}

/** One CSV line into cells ("quoted, cells" and doubled quotes are understood). */
function cells(line) {
  const out = [];
  let cur = '';
  let quoted = false;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (quoted) {
      if (ch === '"' && line[i + 1] === '"') {
        cur += '"';
        i += 1;
      } else if (ch === '"') quoted = false;
      else cur += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ',') {
      out.push(cur.trim());
      cur = '';
    } else cur += ch;
  }
  out.push(cur.trim());
  return out;
}

const HEADER = {
  empcode: 'empCode',
  eid: 'empCode',
  employeeid: 'empCode',
  effectivefrom: 'effectiveFrom',
  weeklyoffdays: 'days',
  weeklyoff: 'days',
  days: 'days',
  note: 'note',
};

/**
 * The rows of an employee weekly-off CSV for the import call: columns EID, Effective from (YYYY-MM-DD), Weekly off days
 * (names such as "Saturday, Wednesday", the cell quoted) and Note, in any order; the first line names them. Extra columns
 * (the download has the name, branch and department too) are ignored.
 */
export function parseWeeklyOffCsv(text) {
  const lines = String(text ?? '')
    .replace(/^\uFEFF/, '')
    .split(/\r?\n/)
    .filter((l) => l.trim());
  if (lines.length < 2) return [];
  const head = cells(lines[0]).map((h) => HEADER[h.toLowerCase().replace(/[^a-z]/g, '')] ?? null);
  return lines.slice(1).map((line) => {
    const row = {};
    cells(line).forEach((c, i) => {
      if (head[i]) row[head[i]] = c;
    });
    return row;
  });
}
