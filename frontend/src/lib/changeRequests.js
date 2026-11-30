/*
 * Profile change requests and the company-wide change history (EV-8), as RigoHR's Data Change Request: General and
 * Critical (bank, ID and HR changes), filters by date, employee, section, action and who started it, and paging.
 */

export const CHANGE_VIEWS = [
  { value: 'general', label: 'General' },
  { value: 'critical', label: 'Critical' },
];

export const REQUEST_STATUSES = [
  { value: 'pending', label: 'Waiting' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Declined' },
  { value: 'all', label: 'All' },
];

/** A request's own status, as a word and a tone (a dot and a word on screen). */
const STATUS = {
  pending: { label: 'Waiting', tone: 'warning' },
  approved: { label: 'Approved', tone: 'success' },
  rejected: { label: 'Not approved', tone: 'danger' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
};

export const ACTIONS = [
  { value: 'add', label: 'Add' },
  { value: 'edit', label: 'Edit' },
  { value: 'delete', label: 'Delete' },
];

export const INITIATED_BY = [
  { value: 'self', label: 'Self' },
  { value: 'admin', label: 'Admin' },
];

export const CHANGE_FILTERS = { from: '', to: '', employeeId: '', section: '', action: '', initiatedBy: '' };

export function changeViewOf(v) {
  return CHANGE_VIEWS.some((x) => x.value === v) ? v : 'general';
}

export function requestStatusOf(v) {
  return REQUEST_STATUSES.some((x) => x.value === v) ? v : 'pending';
}

export function requestStatus(v) {
  return STATUS[v] ?? { label: v ?? '—', tone: 'neutral' };
}

export function actionLabel(v) {
  return ACTIONS.find((a) => a.value === v)?.label ?? '—';
}

export function initiatedLabel(v) {
  return INITIATED_BY.find((a) => a.value === v)?.label ?? '—';
}

/** "General (3)" for the view switch. */
export function viewTabLabel(value, counts) {
  const label = CHANGE_VIEWS.find((x) => x.value === value)?.label ?? value;
  const n = counts?.[value];
  return n === undefined || n === null ? label : `${label} (${n})`;
}

function withFilters(f, out) {
  for (const k of Object.keys(CHANGE_FILTERS)) if (f[k]) out[k] = f[k];
  return out;
}

/** The query for GET /people/change-requests. */
export function changeParams(f, pageSize) {
  return withFilters(f, {
    view: changeViewOf(f.view),
    status: requestStatusOf(f.status),
    page: Math.max(1, Number(f.page) || 1),
    pageSize,
  });
}

/** The query for GET /people/field-history (the same filters, no status). */
export function historyParams(f, pageSize) {
  return withFilters(f, { view: changeViewOf(f.view), page: Math.max(1, Number(f.page) || 1), pageSize });
}

/** Whether a filter beyond the view, status and page is set. */
export function changesFiltered(f) {
  return Object.keys(CHANGE_FILTERS).some((k) => !!f[k]);
}
