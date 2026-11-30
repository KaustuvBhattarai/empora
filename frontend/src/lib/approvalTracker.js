/*
 * The approval tracker (EV-7), as RigoHR's Approval Tracker: every request of every employee by state, for HR and
 * administrators. The server works out the states; these helpers name them and build the query.
 */

/** RigoHR's states, in its order. */
export const TRACKER_STATES = [
  { value: 'pending', label: 'Pending', tone: 'warning' },
  { value: 'further', label: 'Waiting additional approval', tone: 'info' },
  { value: 'overdue', label: 'Approval overdue', tone: 'danger' },
  { value: 'crossed', label: 'Event crossed', tone: 'danger' },
  { value: 'approved', label: 'Approved', tone: 'success' },
  { value: 'declined', label: 'Rejected or cancelled', tone: 'neutral' },
];

/** A request's own state (the row's), as a word and a tone. */
const REQUEST_STATE = {
  pending: { label: 'Pending', tone: 'warning' },
  approved: { label: 'Approved', tone: 'success' },
  rejected: { label: 'Rejected', tone: 'danger' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
};

/** One level of the chain: approved, pending, waiting, rejected, cancelled or not reached. */
const LEVEL_STATE = {
  approved: { label: 'Approved', tone: 'success' },
  pending: { label: 'Pending', tone: 'warning' },
  waiting: { label: 'Waiting', tone: 'neutral' },
  rejected: { label: 'Rejected', tone: 'danger' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
  skipped: { label: 'Not reached', tone: 'neutral' },
};

const FLAG_LABEL = { overdue: 'Approval overdue', crossed: 'Event crossed' };

export const TRACKER_FILTERS = { from: '', to: '', employeeId: '', objectType: '', leaveTypeId: '', branchId: '', orgUnitId: '' };

/** The state tab from the URL; anything else is Pending. */
export function trackerStateOf(v) {
  return TRACKER_STATES.some((s) => s.value === v) ? v : 'pending';
}

export function trackerState(v) {
  return TRACKER_STATES.find((s) => s.value === v) ?? TRACKER_STATES[0];
}

export function requestState(v) {
  return REQUEST_STATE[v] ?? { label: v ?? '—', tone: 'neutral' };
}

export function levelState(v) {
  return LEVEL_STATE[v] ?? { label: v ?? '—', tone: 'neutral' };
}

export function flagLabel(f) {
  return FLAG_LABEL[f] ?? f;
}

/** "Pending (4)" for a state tab. */
export function stateTabLabel(value, counts) {
  const n = counts?.[value];
  return n === undefined || n === null ? trackerState(value).label : `${trackerState(value).label} (${n})`;
}

/** The query for GET /workflow/tracker: the state, the filters that are set, the page and its size. A leave type
 * only applies to leave. */
export function trackerParams(f, pageSize) {
  const out = { state: trackerStateOf(f.state), page: Math.max(1, Number(f.page) || 1), pageSize };
  for (const k of Object.keys(TRACKER_FILTERS)) if (f[k]) out[k] = f[k];
  if (out.leaveTypeId && out.objectType && out.objectType !== 'leave_request') delete out.leaveTypeId;
  return out;
}

/** Whether any filter beyond the state tab is set. */
export function trackerFiltered(f) {
  return Object.keys(TRACKER_FILTERS).some((k) => !!f[k]);
}

/** "L1 approved, L2 pending" for a row's chain. */
export function progressText(progress) {
  return (progress ?? []).map((p) => `L${p.level} ${levelState(p.state).label.toLowerCase()}`).join(', ');
}

/** The names a request is waiting on, or a dash. */
export function pendingOnText(row) {
  const names = (row?.pendingOn ?? []).map((p) => p.name).filter(Boolean);
  return names.length ? names.join(', ') : '—';
}

/** Note rules shared by Force approve, Change approver and Cancel: at least three characters. */
export function noteOk(note) {
  return (note ?? '').trim().length >= 3;
}
