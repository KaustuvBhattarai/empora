import { del, get, patch, post, put } from './client';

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
