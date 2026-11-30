/** Pure helpers of the Night shifts page (RigoHR's Overnight Attendance Check). */
import { addDays } from '../../lib/format';

/** RigoHR's states: a day to fix, and a day whose punches HR moved. */
export const STATES = [
  { value: 'all', label: 'All' },
  { value: 'time_issue', label: 'Time issue' },
  { value: 'edited', label: 'Edited' },
];
export const STATE_LABEL = { time_issue: 'Time issue', edited: 'Edited' };
export const STATE_TONE = { time_issue: 'warning', edited: 'info' };

/** RigoHR's three places for a punch, relative to the punch's own day. */
export const CHOICES = [
  { value: 'in', label: 'This day check-in' },
  { value: 'prev_out', label: 'Previous day check-out' },
  { value: 'out', label: 'This day check-out' },
];

/** Where a punch is now: moved to the day before as a check-out, or its own day's check-in or check-out (null: not set). */
export function choiceOf(punch, day) {
  if (punch.movedTo && punch.movedTo === addDays(day, -1)) return 'prev_out';
  if (punch.direction === 'in') return 'in';
  if (punch.direction === 'out') return 'out';
  return null;
}

/** The move request for a choice, for a punch recorded on `day`. */
export function moveBody(choice, day, reason) {
  if (choice === 'prev_out') return { localDate: addDays(day, -1), direction: 'out', reason };
  return { localDate: day, direction: choice, reason };
}

/** The punches whose place changed: [{id, day, choice}]. */
export function changedMoves(groups, picks) {
  return groups.flatMap(({ day, punches }) =>
    punches.filter((p) => picks[p.id] && picks[p.id] !== choiceOf(p, day)).map((p) => ({ id: p.id, day, choice: picks[p.id] })),
  );
}

/** "21:55 in" for a punch, with where HR moved it. */
export function punchText(p, day) {
  const dir = p.direction === 'in' ? 'in' : p.direction === 'out' ? 'out' : '';
  const moved = p.movedTo && p.movedTo !== day ? ' (previous day)' : '';
  return `${p.time}${dir ? ` ${dir}` : ''}${moved}`;
}
