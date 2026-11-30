/*
 * The Events and History table of the employee record (docs/rigo-parity CH-6): Rigo's tabs and the Before and After
 * cells. Unit-tested in eventsHistory.test.js.
 */

/** Rigo's tabs, in its order; the value is the API's `category` (null: every event). */
export const EVENT_TABS = [
  { value: 'all', label: 'Everything' },
  { value: 'transfer', label: 'Transfer' },
  { value: 'position', label: 'Position change' },
  { value: 'pay', label: 'Pay change' },
];

export function eventsIn(events, tab) {
  const list = events ?? [];
  return tab && tab !== 'all' ? list.filter((e) => e.category === tab) : list;
}

/** One side of the event's changes as lines, "Branch: Pokhara"; an unknown value is a dash. */
export function sideLines(changes, side) {
  return (changes ?? []).map((c) => `${c.label}: ${c[side] ?? '—'}`);
}
