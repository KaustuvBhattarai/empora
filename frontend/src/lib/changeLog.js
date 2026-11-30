/**
 * The company-wide change log (docs/rigo-parity/10-admin.md AD-8), as Rigo's Change Logs: sign-ins and accounts,
 * employee records, and settings, each with filters. Pure, so it is unit-tested (changeLog.test.js).
 */

export const LOG_STREAMS = [
  { value: 'signins', label: 'Sign-ins' },
  { value: 'records', label: 'Employee records' },
  { value: 'settings', label: 'Settings' },
];

/** The filters in the address; the employee and branch apply to employee records only. */
export const LOG_FILTERS = { from: '', to: '', employeeId: '', branchId: '', section: '', action: '' };
export const LOG_DEFAULTS = { stream: 'records', ...LOG_FILTERS, page: 1 };

const ACTIONS = {
  signins: [
    { value: 'login', label: 'Signed in' },
    { value: 'login_failed', label: 'Sign-in failed' },
    { value: 'password_change', label: 'Password changed' },
    { value: 'password_reset', label: 'Password reset' },
    { value: 'company_switch', label: 'Switched company' },
    { value: 'two_factor_reset', label: 'Two-step sign-in reset' },
    { value: 'create', label: 'Account added' },
    { value: 'update', label: 'Account changed' },
    { value: 'assign', label: 'Role given' },
    { value: 'unassign', label: 'Role taken away' },
  ],
  records: [
    { value: 'add', label: 'Add' },
    { value: 'edit', label: 'Edit' },
    { value: 'delete', label: 'Delete' },
  ],
  settings: [
    { value: 'create', label: 'Added' },
    { value: 'update', label: 'Changed' },
    { value: 'delete', label: 'Removed' },
  ],
};

export function streamOf(v) {
  return LOG_STREAMS.some((s) => s.value === v) ? v : 'records';
}

export function logActions(stream) {
  return ACTIONS[streamOf(stream)];
}

/** The action of a row in words: the stream's own label, else the code made readable. */
export function logActionLabel(stream, action) {
  const hit = logActions(stream).find((a) => a.value === action);
  if (hit) return hit.label;
  const t = String(action ?? '').replace(/_/g, ' ');
  return t ? t[0].toUpperCase() + t.slice(1) : '—';
}

/** The query for one page: blanks left out, the employee and branch only for employee records. */
export function logParams(f, pageSize) {
  const stream = streamOf(f.stream);
  const out = { stream, page: Math.max(1, Number(f.page) || 1), pageSize };
  for (const k of Object.keys(LOG_FILTERS)) {
    if (!f[k]) continue;
    if ((k === 'employeeId' || k === 'branchId') && stream !== 'records') continue;
    out[k] = f[k];
  }
  return out;
}

/** Whether a filter is set (the stream and page are not filters). */
export function logFiltered(f) {
  return Object.keys(LOG_FILTERS).some((k) => !!f[k]);
}

/** A row's changes, at most `max` lines, with how many more there are. */
export function changeLines(changes, max = 4) {
  const all = changes ?? [];
  return { lines: all.slice(0, max), more: Math.max(0, all.length - max) };
}
