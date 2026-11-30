/** RigoHR's Salary Attendance (AT-4): what the grid shows besides the codes. */

/** Each employee's attendance state in the run: a dot and a word. */
export const STATUS = {
  calculated: { word: 'Calculated', tone: 'info' },
  locked: { word: 'Locked', tone: 'success' },
  reopened: { word: 'Re-opened', tone: 'warning' },
};
export const statusOf = (s) => STATUS[s] ?? { word: s ?? '—', tone: 'neutral' };

/** The totals columns, in RigoHR's order. */
export const TOTAL_COLUMNS = [
  ['present', 'P'],
  ['leave', 'Leave'],
  ['absent', 'ABS'],
  ['upl', 'UPL'],
  ['ded', 'DED'],
  ['paid_days', 'Paid days'],
  ['lop_days', 'Loss of pay'],
];

/** The run to show: the one asked for, else the newest regular run that is not cancelled. */
export function pickRun(runs = [], asked) {
  if (asked && runs.some((r) => r.id === asked)) return asked;
  const regular = runs.filter((r) => r.run_type === 'regular' && r.status !== 'cancelled');
  regular.sort((a, b) => String(b.created_at ?? '').localeCompare(String(a.created_at ?? '')));
  return regular[0]?.id ?? null;
}

/** Re-opening is offered while the run is not approved or locked, for an employee whose attendance is locked or calculated. */
export const canReopen = (run, row) =>
  !!run && ['draft', 'preflight_failed', 'computed', 'reviewed'].includes(run.status) && row?.status !== 'reopened';

/** "Attendance locked up to 10 Sep" when the cut-off is before the period's end. */
export const cutoffNote = (period) => (period && period.cutoff && period.cutoff < period.endAd ? period.cutoff : null);
