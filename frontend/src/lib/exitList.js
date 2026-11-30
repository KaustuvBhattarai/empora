/**
 * The exits list as RigoHR's separation screens show it (EV-10): four tabs, the filters sent to the server, and the
 * words for a last working day against the current pay period (RigoHR's future, current and past).
 */
export const EXIT_TABS = [
  { value: 'open', label: 'In progress', csv: 'exits-in-progress' },
  { value: 'left', label: 'Left', csv: 'exits-left' },
  { value: 'declined', label: 'Declined and cancelled', csv: 'exits-declined' },
  { value: 'rehired', label: 'Rehired', csv: 'exits-rehired' },
];
// Links made before the tabs: "completed" was Left, "all" opens In progress.
const TAB_ALIAS = { completed: 'left', all: 'open' };

/** The tab a URL value names; anything else is In progress. */
export function exitTab(v) {
  const t = TAB_ALIAS[v] ?? v;
  return EXIT_TABS.some((x) => x.value === t) ? t : 'open';
}

export const PAY_PERIODS = [
  { value: 'future', label: 'Future', tone: 'info', hint: 'Last working day in a later pay period' },
  { value: 'current', label: 'Current', tone: 'warning', hint: 'Last working day in this pay period' },
  { value: 'past', label: 'Past', tone: 'neutral', hint: 'Last working day in an earlier pay period' },
];

/** A row's pay period as a word and a tone, or null when it is not known. */
export function periodStatus(period) {
  return PAY_PERIODS.find((p) => p.value === period) ?? null;
}

export const EXIT_STAGES = ['pending', 'accepted', 'overdue'];
const ISO = /^\d{4}-\d{2}-\d{2}$/;
const PLACE_KEYS = ['branchId', 'orgUnitId', 'level'];

/** The list request for these filters: only well-formed values are sent, and a stage only on the In progress tab. */
export function exitListParams(f, search, pageSize) {
  const tab = exitTab(f.status);
  const p = { tab, page: Math.max(1, Math.floor(Number(f.page)) || 1), pageSize };
  if (search) p.search = search;
  if (tab === 'open' && EXIT_STAGES.includes(f.filter)) p.stage = f.filter;
  if (ISO.test(f.lwdFrom ?? '')) p.lwdFrom = f.lwdFrom;
  if (ISO.test(f.lwdTo ?? '')) p.lwdTo = f.lwdTo;
  if (periodStatus(f.when)) p.when = f.when;
  for (const k of PLACE_KEYS) if (f[k]) p[k] = f[k];
  return p;
}

/** Whether any filter beyond the tab is in use (for "Clear filters" and the empty state). */
export function exitFiltered(f) {
  return Boolean(
    (f.search ?? '').trim() || ISO.test(f.lwdFrom ?? '') || ISO.test(f.lwdTo ?? '') || periodStatus(f.when) || PLACE_KEYS.some((k) => f[k]),
  );
}

/** "Left (523)": a tab's label with its count once the counts are in. */
export function tabLabel(tab, counts) {
  const t = EXIT_TABS.find((x) => x.value === tab);
  const n = counts?.[tab];
  return n === undefined || n === null ? t.label : `${t.label} (${n})`;
}

/** The CSV file name for a tab. */
export function exitCsvName(tab) {
  return `${EXIT_TABS.find((x) => x.value === exitTab(tab)).csv}.csv`;
}
