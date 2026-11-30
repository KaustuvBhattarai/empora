/*
 * The attendance history import page (docs: attendance_tools/history_import.py): the options sent with the file and the
 * rows the preview shows. Unit-tested in historyImport.test.js.
 */

/** The BS year and month to send with the file, only the ones filled in and in range. */
export function historyOptions(bsYear, bsMonth) {
  const y = Number(bsYear);
  const m = Number(bsMonth);
  return {
    ...(Number.isInteger(y) && y >= 2000 && y <= 2200 ? { bsYear: y } : {}),
    ...(Number.isInteger(m) && m >= 1 && m <= 12 ? { bsMonth: m } : {}),
  };
}

/** The preview rows a stat of the strip selects: 'ok' (no errors), 'bad' (with errors) or all. */
export function historyRows(rows, show) {
  if (show === 'ok') return rows.filter((r) => !r.errors.length);
  if (show === 'bad') return rows.filter((r) => r.errors.length > 0);
  return rows;
}
