/**
 * The employee events register (EV-9), as RigoHR's Employee Events: the states, the filters sent to the server, and
 * which approval chain an event goes through when a second HR user must approve it.
 */
export const EVENT_STATES = [
  { value: 'waiting', label: 'Waiting', tone: 'warning', csv: 'waiting' },
  { value: 'scheduled', label: 'Scheduled', tone: 'info', csv: 'scheduled' },
  { value: 'applied', label: 'Applied', tone: 'success', csv: 'applied' },
  { value: 'declined', label: 'Declined', tone: 'danger', csv: 'declined' },
  { value: 'cancelled', label: 'Cancelled', tone: 'neutral', csv: 'cancelled' },
];

/** The state a URL value names; anything else is Waiting (RigoHR opens on its new requests). */
export function eventStateOf(v) {
  return EVENT_STATES.some((s) => s.value === v) ? v : 'waiting';
}

/** A row's state as a word and a tone. */
export function eventState(state) {
  return EVENT_STATES.find((s) => s.value === state) ?? { label: state ?? '—', tone: 'neutral' };
}

const ISO = /^\d{4}-\d{2}-\d{2}$/;
const KEYS = ['employeeId', 'category', 'branchId', 'orgUnitId'];

/** The register request for these filters: only well-formed values are sent. */
export function eventListParams(f, pageSize) {
  const p = { state: eventStateOf(f.state), page: Math.max(1, Math.floor(Number(f.page)) || 1), pageSize };
  if (ISO.test(f.from ?? '')) p.from = f.from;
  if (ISO.test(f.to ?? '')) p.to = f.to;
  for (const k of KEYS) if (f[k]) p[k] = f[k];
  return p;
}

/** Whether any filter beyond the state is in use. */
export function eventsFiltered(f) {
  return Boolean(ISO.test(f.from ?? '') || ISO.test(f.to ?? '') || KEYS.some((k) => f[k]));
}

/** "Applied (12)": a state's label with its count once the counts are in. */
export function stateTabLabel(state, counts) {
  const n = counts?.[state];
  const label = eventState(state).label;
  return n === undefined || n === null ? label : `${label} (${n})`;
}

// The career kinds a second HR user approves when maker-checker is on, each with its own approval chain.
const CHAIN_KINDS = [
  'promotion',
  'transfer',
  'designation_change',
  'grade_change',
  'manager_change',
  'employment_type_change',
  'salary_revision',
  'confirmation',
  'rehire',
];

/** The approval chain an event goes through, or null when it applies without one. */
export function approvalTypeFor(kind, details, makerChecker) {
  if (!makerChecker) return null;
  if (kind === 'separation') return details?.separationType === 'termination' ? 'termination' : 'separation';
  return CHAIN_KINDS.includes(kind) ? kind : null;
}

/** A before or after value as the page shows it: dates (YYYY-MM-DD) in the page's date format, the rest as they are. */
export function lineValue(v, fmtDate) {
  if (v === null || v === undefined || v === '') return '—';
  return ISO.test(String(v)) ? fmtDate(String(v)) : String(v);
}
