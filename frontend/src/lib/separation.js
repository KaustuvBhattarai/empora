/**
 * Separations as RigoHR shows them at HKU (EV-5, EV-6): the "Do not process pay" and "Without settlement" flags, the
 * Pay and Settlement processing columns, and the settlement review's sums.
 */

/** RigoHR's flags, with the help text the record form and the exit drawer show under each switch. */
export const SEPARATION_FLAGS = [
  {
    key: 'doNotProcessPay',
    field: 'do_not_process_pay',
    label: 'Do not process pay',
    help: 'Pay runs leave this person out from the month of the last working day until you clear it. The final settlement pays that month.',
  },
  {
    key: 'withoutSettlement',
    field: 'without_settlement',
    label: 'Without settlement',
    help: 'Record only: no final settlement is needed, and the exit completes without one.',
  },
];

/** The Pay column: RigoHR's "Process pay" or "Do not process pay", as a tone and a word. */
export function payStatus(row) {
  return row?.do_not_process_pay ? { tone: 'warning', label: 'Do not process pay' } : { tone: 'success', label: 'Process pay' };
}

/** The Settlement processing column: RigoHR's "Yes" or "Record only". */
export function settlementStatus(row) {
  return row?.without_settlement ? { tone: 'neutral', label: 'Record only' } : { tone: 'info', label: 'Yes' };
}

/** The body of a flag change from the drawer: only what differs from the exit, with the note when one is typed. */
export function flagChanges(row, next) {
  const out = {};
  for (const f of SEPARATION_FLAGS) {
    if (Boolean(next[f.key]) !== Boolean(row?.[f.field])) out[f.key] = Boolean(next[f.key]);
  }
  const note = (next.flagsNote ?? '').trim();
  if (note !== (row?.flags_note ?? '')) out.flagsNote = note || null;
  return out;
}
