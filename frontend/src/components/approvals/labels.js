/*
 * Words for the parts of an approval chain, as the server words them (empora/workflow/flows.py step_label), so the
 * Details dialog says "Line manager, then HR" rather than the stored codes. No React here, so it is tested in Node.
 */
import { humanize } from '../../lib/approvals';

const KIND_LABEL = {
  manager: 'Line manager',
  manager2: "Manager's manager",
  department_head: 'Department head',
  branch_head: 'Branch head',
  user: 'Named person',
  group: 'Group',
};
const ROLE_LABEL = {
  hr: 'HR',
  admin: 'Admin',
  payroll_admin: 'Payroll admin',
  attendance_admin: 'Attendance admin',
  recruiter: 'Recruiter',
};

/** The name of one step of a chain: its own label, else its kind (line manager, a named person), else its role. */
export function stepLabel(step) {
  if (!step) return 'Approver';
  if (step.label) return String(step.label);
  const kind = step.kind || (step.role === 'manager' ? 'manager' : 'role');
  if (kind !== 'role') return KIND_LABEL[kind] ?? humanize(kind);
  return step.role ? (ROLE_LABEL[step.role] ?? humanize(step.role)) : 'Approver';
}
