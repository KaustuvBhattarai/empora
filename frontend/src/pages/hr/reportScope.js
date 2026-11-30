/** Report date and scope of a builder definition (RigoHR's HR Master "Report Date" and "Scope"). */
import { dualDate } from '../../lib/format';

export const SCOPES = [
  { value: 'current', label: 'Current' },
  { value: 'left', label: 'Left' },
  { value: 'everyone', label: 'Everyone' },
];

/** The scope of a definition; one saved before scopes existed has only includeExited (true: everyone). */
export const scopeOf = (def) => def?.scope ?? (def?.includeExited ? 'everyone' : 'current');

/** "Current on 11 Mangsir 2083": who a result lists, and on which day. */
export function scopeHeader(def, today) {
  const label = SCOPES.find((s) => s.value === scopeOf(def))?.label ?? 'Current';
  return `${label} on ${dualDate(def?.asOf || today).bsLong}`;
}

/** Who "no filters" includes, in words. */
export const everyoneText = (def) =>
  ({ current: 'every current employee', left: 'everyone who has left', everyone: 'every employee, current or left' })[scopeOf(def)];
