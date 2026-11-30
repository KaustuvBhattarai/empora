import { withFilters } from './useUrlFilters';

/** RigoHR's Leave & Time dashboard (AT-16): the day switcher, where each tile leads, and the donut's parts. */

/** The switcher's names for the days the server offers (today first). */
export const DAY_NAMES = ['Today', 'Yesterday', 'Day before'];
export const dayOptions = (days = []) => days.map((d, i) => ({ value: d, label: DAY_NAMES[i] ?? d }));

/** A tile opens the Today page for that day, filtered to its people (On Holiday has no filter of its own). */
export const tileLink = (tile, date) => withFilters('/attendance', tile.view ? { date, filter: tile.view } : { date });

/** A pending count opens Approvals at its first request type. */
export const pendingLink = (p) => withFilters('/approvals', { kind: p.kinds?.[0] ?? 'all' });

/** The donut: the tiles and "Not calculated", so its slices add up to the head count. */
export function donutParts(d) {
  if (!d) return [];
  return [
    ...d.tiles.map((t) => ({ label: t.label, count: Number(t.value) || 0 })),
    { label: 'Not calculated', count: Number(d.notCalculated) || 0 },
  ];
}

/** Whether the tiles and "Not calculated" account for everyone on record. */
export const addsUp = (d) => donutParts(d).reduce((s, p) => s + p.count, 0) === Number(d?.headcount ?? 0);

/** The Whereabout list's dot for each kind of day. */
const WHERE_TONE = {
  work: 'success',
  leave: 'info',
  travel: 'info',
  wfh: 'info',
  field: 'info',
  holiday: 'neutral',
  weekly_off: 'neutral',
};
export const whereTone = (kind) => WHERE_TONE[kind] ?? 'neutral';
