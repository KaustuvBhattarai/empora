/** Report date and scope of a builder definition (RigoHR's HR Master "Report Date" and "Scope"). */
import { adToBs, fiscalYearOf } from '@/lib/bs-calendar';
import { dualDate } from '../../lib/format';

// RigoHR's labels (Active / Retired / All) over Empora's values (current / left / everyone).
export const SCOPES = [
  { value: 'current', label: 'Active' },
  { value: 'left', label: 'Retired' },
  { value: 'everyone', label: 'All' },
];

/** The scope of a definition; one saved before scopes existed has only includeExited (true: everyone). */
export const scopeOf = (def) => def?.scope ?? (def?.includeExited ? 'everyone' : 'current');

/** "Active on 11 Mangsir 2083": who a result lists, and on which day. */
export function scopeHeader(def, today) {
  const label = SCOPES.find((s) => s.value === scopeOf(def))?.label ?? 'Active';
  return `${label} on ${dualDate(def?.asOf || today).bsLong}`;
}

/** Who "no filters" includes, in words. */
export const everyoneText = (def) =>
  ({ current: 'every active employee', left: 'everyone who has left', everyone: 'every employee, active or left' })[scopeOf(def)];

/** RigoHR's "View by" of Branch Movement and Service Period (Placement periods and Transfers). */
export const VIEW_BY = [
  { value: 'branch', label: 'Branch' },
  { value: 'department', label: 'Department' },
  { value: 'job_status', label: 'Job status' },
];

/** The window a definition runs on: by default Shrawan 1 of the fiscal year to the report date, as RigoHR opens. */
export function windowOf(def, today) {
  const to = def?.window?.to || def?.asOf || today;
  return { from: def?.window?.from || fiscalYearOf(adToBs(to)).startAd, to };
}
