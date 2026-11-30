/** The late penalty report's day-by-day grid (AT-18): two rows a person, In (minutes late) and Out (minutes early). */

/**
 * Rows of the grid: for each line an In row and an Out row (Rigo's Type In / Type Out), a cell per date of the period
 * ('' on a day with nothing to count), and the row total.
 */
export function gridRows(lines, dates) {
  const out = [];
  for (const l of lines ?? []) {
    const byDate = Object.fromEntries((l.days ?? []).map((d) => [d.date, d]));
    for (const [type, key, total] of [
      ['In', 'in', l.totalLate],
      ['Out', 'out', l.totalEarly],
    ]) {
      out.push({
        key: `${l.employeeId}:${type}`,
        employeeId: l.employeeId,
        name: l.name,
        empCode: l.empCode,
        type,
        first: type === 'In',
        // Each cell: the minutes ('' when none), and whether the day passed the cut-off (Rigo's C/O).
        cells: (dates ?? []).map((d) => {
          const day = byDate[d.date];
          if (!day) return { text: '', cut: false };
          if (key === 'out' && day.noOut) return { text: 'No out', cut: false };
          return { text: day[key] ? day[key] : '', cut: !!day[key === 'in' ? 'inCut' : 'outCut'] };
        }),
        total: total ?? 0,
      });
    }
  }
  return out;
}

/** Whether a period is a whole BS month (from its first to its last day). */
export function isWholeMonth(period) {
  return !!period && period.from === period.monthStart && period.to === period.monthEnd;
}

/** Check a custom period: from before to, at most 62 days, inside what the browser can say. Returns '' when fine. */
export function periodProblem(from, to) {
  if (!from || !to) return 'Choose both dates.';
  if (from > to) return 'The period must end on or after its first day.';
  const days = Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000) + 1;
  if (days > 62) return 'A period can be at most 62 days.';
  return '';
}
