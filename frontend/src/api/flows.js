import { del, download, get, patch, post, put, qs } from './client';

/** Step as sent to the server (kind plus the field that kind needs). */
export const flows = {
  config: () => get('/workflow/flows/config'),
  setDefault: (objectType, steps) => put(`/workflow/flows/defaults/${objectType}`, { steps }),
  create: (b) => post('/workflow/flows', b),
  update: (id, b) => patch(`/workflow/flows/${id}`, b),
  remove: (id) => del(`/workflow/flows/${id}`),
  createGroup: (b) => post('/workflow/groups', b),
  updateGroup: (id, b) => patch(`/workflow/groups/${id}`, b),
  removeGroup: (id) => del(`/workflow/groups/${id}`),
  preview: (q) => get('/workflow/preview', q),
  verify: (objectType) => get('/workflow/verify', objectType ? { objectType } : undefined),
  // AD-4: the check as one row per employee and type, its CSV, Rigo's export compared and migrated, flows by person.
  verifyRows: (q) => get('/workflow/verify', q),
  verifyCsv: (q) => download(`/workflow/verify${qs({ ...q, format: 'csv' })}`, 'approval-check.csv'),
  compare: (csv) => post('/workflow/verify/compare', { csv }),
  migratePreview: (csv) => post('/workflow/migrate/preview', { csv }),
  migrateApply: (csv) => post('/workflow/migrate/apply', { csv }),
  byPerson: (employeeId) => get('/workflow/flows', { person: employeeId }),
  delegates: (all = false) => get('/workflow/delegates', all ? { all: 1 } : undefined),
  addDelegate: (b) => post('/workflow/delegates', b),
  cancelDelegate: (id) => del(`/workflow/delegates/${id}`),
  // Approver update (EV-14): approvers to review, Replace approver, Keep, and the update history.
  approverReview: () => get('/workflow/approver-review'),
  replaceApprover: (b) => post('/workflow/replace-approver', b),
  keepApprover: (b) => post('/workflow/approver-review/keep', b),
  approverChanges: () => get('/workflow/approver-changes'),
  // Approver absences (EV-15): approvers with full-day leave in the next days, and every replacement ever set.
  absences: (days = 30) => get('/workflow/absences', { days }),
  delegateHistory: () => get('/workflow/delegates/history'),
};

/** Turn a stored step back into the form the editor uses. */
export function toStepInput(s) {
  const kind = s.kind ?? (s.role === 'manager' ? 'manager' : 'role');
  const out = { kind };
  if (kind === 'role') out.role = s.role;
  if (s.userId) out.userId = s.userId;
  if (s.groupId) out.groupId = s.groupId;
  // A step of several approvers (AD-5): its members, each a one-approver step.
  if (kind === 'any' || kind === 'all') out.members = (s.members ?? []).map(toStepInput);
  if (s.minAmount !== undefined) out.minAmount = s.minAmount;
  if (s.label) out.label = s.label;
  return out;
}
