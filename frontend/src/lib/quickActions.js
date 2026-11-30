/*
 * Quick actions for the command palette: the everyday jobs, each a link to the existing page where it is done.
 * The palette shows only the ones this person can open (canOpen), so nobody is sent to "not available".
 */
export const QUICK_ACTIONS = [
  { id: 'qa:approve', label: 'Approve requests', path: '/approvals', keywords: ['approve', 'reject', 'inbox', 'pending'] },
  { id: 'qa:leave', label: 'Apply for leave', path: '/me/leave', keywords: ['holiday', 'time off', 'sick', 'request leave'] },
  { id: 'qa:payslip', label: 'Download my payslip', path: '/me/payslips', keywords: ['salary', 'pay slip', 'pdf'] },
  { id: 'qa:claim', label: 'Claim an expense', path: '/me/claims', keywords: ['reimbursement', 'receipt', 'bill'] },
  { id: 'qa:help', label: 'Ask HR a question', path: '/me/help', keywords: ['ticket', 'help desk', 'support'] },
  { id: 'qa:in', label: "See who's in today", path: '/attendance', keywords: ['present', 'late', 'absent', 'team today'] },
  { id: 'qa:fix', label: 'Assign time', path: '/attendance/fix', keywords: ['correction', 'forgot to clock', 'fix a missed punch'] },
  { id: 'qa:employee', label: 'Find or add an employee', path: '/employees', keywords: ['new joiner', 'hire', 'staff list'] },
  { id: 'qa:payroll', label: 'Open pay runs', path: '/payroll', keywords: ['run payroll', 'salary sheet'] },
  { id: 'qa:report', label: 'Download a report', path: '/reports', keywords: ['csv', 'excel', 'register', 'export'] },
];

/** The quick actions this person can open, given `canOpen(path)`. */
export function quickActionsFor(canOpen) {
  return QUICK_ACTIONS.filter((a) => canOpen(a.path));
}
