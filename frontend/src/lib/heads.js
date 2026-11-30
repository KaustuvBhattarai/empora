/*
 * Branch manager and department head appointments (docs/rigo-parity CH-8): Rigo's Assignment tabs, the state of a
 * row as a dot and a word, which actions a row offers, and the request body of the form.
 */

export const HEAD_TABS = [
  { value: 'branch', label: 'Branch managers' },
  { value: 'unit', label: 'Department heads' },
  { value: 'history', label: 'History' },
];

export const HEAD_KINDS = [
  { value: 'regular', label: 'Regular' },
  { value: 'acting', label: 'Acting' },
];

const STATES = {
  requested: { label: 'Requested', tone: 'warning' },
  completion_requested: { label: 'Completion requested', tone: 'warning' },
  upcoming: { label: 'Approved, starts later', tone: 'info' },
  in_force: { label: 'Approved', tone: 'success' },
  ended: { label: 'Completed', tone: 'neutral' },
  rejected: { label: 'Rejected', tone: 'danger' },
  cancelled: { label: 'Withdrawn', tone: 'neutral' },
};

/** The row's state as Rigo words it (Requested, Approved, Rejected, Completed). */
export const headState = (state) => STATES[state] ?? { label: String(state ?? ''), tone: 'neutral' };

/** What a row offers besides View: Edit and Delete while the request waits, Complete once approved. */
export function headActions(row) {
  const waiting = row.status === 'requested';
  return {
    edit: waiting,
    withdraw: waiting,
    complete: row.status === 'approved' && !row.completionEnd,
  };
}

/** The list's query for a tab and the filters. */
export function headQuery(tab, f) {
  const q = tab === 'history' ? { view: 'history' } : { scope: tab };
  if (f.q) q.q = f.q;
  if (f.branchId) q.branchId = f.branchId;
  if (f.orgUnitId) q.orgUnitId = f.orgUnitId;
  if (f.kind) q.kind = f.kind;
  return q;
}

/** A new appointment's form, or the form of a waiting one. */
export function headForm(scope, row = null) {
  if (row) {
    return {
      scope: row.scope,
      placeId: row.placeId,
      employeeId: row.employeeId,
      kind: row.kind,
      reason: row.reason ?? '',
      startDate: row.startDate,
      endDate: row.endDate ?? null,
      letterNo: row.letterNo ?? '',
      note: row.note ?? '',
      file: null,
    };
  }
  return {
    scope: scope === 'unit' ? 'unit' : 'branch',
    placeId: null,
    employeeId: null,
    kind: 'regular',
    reason: '',
    startDate: null,
    endDate: null,
    letterNo: '',
    note: '',
    file: null,
  };
}

/** The API body of the form (empora/people/serializers.py HeadIn). */
export function headBody(form) {
  const text = (v) => (v && v.trim() ? v.trim() : null);
  return {
    scope: form.scope,
    branchId: form.scope === 'branch' ? form.placeId : null,
    orgUnitId: form.scope === 'unit' ? form.placeId : null,
    employeeId: form.employeeId,
    kind: form.kind,
    reason: text(form.reason),
    startDate: form.startDate,
    endDate: form.endDate || null,
    letterNo: text(form.letterNo),
    note: text(form.note),
    ...(form.file ? { fileId: form.file.id } : {}),
  };
}

export const headFormReady = (form) => Boolean(form.placeId && form.employeeId && form.startDate);
