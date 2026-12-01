/*
 * The Events and History table of the employee record (docs/rigo-parity CH-6): Rigo's tabs and the Before and After
 * cells, and the category-then-event choice of the New Event form. Unit-tested in eventsHistory.test.js.
 */

/** Rigo's tabs, in its order; the value is the API's `category` (null: every event). */
export const EVENT_TABS = [
  { value: 'all', label: 'Everything' },
  { value: 'transfer', label: 'Transfer' },
  { value: 'position', label: 'Position change' },
  { value: 'pay', label: 'Pay change' },
  { value: 'assignment', label: 'Assignment' },
];

export function eventsIn(events, tab) {
  const list = events ?? [];
  return tab && tab !== 'all' ? list.filter((e) => e.category === tab) : list;
}

/** One side of the event's changes as lines, "Branch: Pokhara"; an unknown value is a dash. */
export function sideLines(changes, side) {
  return (changes ?? []).map((c) => `${c.label}: ${c[side] ?? '—'}`);
}

/** Rigo's New Event: the category first, then the event within it. What else HR can record is under Other. */
export const EVENT_CATEGORIES = [
  {
    value: 'position',
    label: 'Position change',
    kinds: [
      'promotion',
      'confirmation',
      'designation_change',
      'grade_change',
      'employment_type_change',
      'level_change',
      'functional_title_change',
      'status_change',
    ],
  },
  { value: 'transfer', label: 'Transfer', kinds: ['transfer', 'manager_change', 'unit_transfer', 'location_transfer'] },
  { value: 'pay', label: 'Pay change', kinds: ['salary_revision'] },
  { value: 'other', label: 'Other', kinds: ['separation', 'rehire', 'note'] },
];

/** The category a kind of event is recorded under. */
export function categoryOfKind(kind) {
  return (EVENT_CATEGORIES.find((c) => c.kinds.includes(kind)) ?? EVENT_CATEGORIES[3]).value;
}

/** The events of a category, from the recorder's list of kinds (each {value, label, hint}). */
export function kindsIn(category, kinds) {
  const c = EVENT_CATEGORIES.find((x) => x.value === category);
  return c ? kinds.filter((k) => c.kinds.includes(k.value)) : [];
}
