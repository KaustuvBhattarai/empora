/** Pure helpers of Attendance issues and notifications (AttendanceIssuesPage). */

/** The filters the page keeps in its URL and sends with every request. */
export const FILTER_KEYS = ['employeeId', 'branchId', 'orgUnitId', 'level', 'employmentType', 'workerCategoryId'];

/** RigoHR's "Status" filter: the employment type of the placement. */
export const EMPLOYMENT_STATUS = [
  { value: 'regular', label: 'Regular' },
  { value: 'work_based', label: 'Work based' },
  { value: 'time_based', label: 'Time based' },
  { value: 'casual', label: 'Casual' },
  { value: 'part_time', label: 'Part time' },
];

/** People with an unexplained absence or a missing punch (the Absent Employees tab). */
export const absentRows = (rows) => rows.filter((r) => r.absent.length > 0 || r.missing.length > 0);

/** The waiting requests of one type ('time' | 'leave'), each with its employee, oldest first. */
export const pendingRows = (rows, type) =>
  rows
    .flatMap((r) =>
      r.pending.filter((p) => p.type === type).map((p) => ({ ...p, employeeId: r.employeeId, empCode: r.empCode, name: r.name })),
    )
    .sort((a, b) => a.createdAt.localeCompare(b.createdAt));

/** "Step 1 of 2", as the Approvals card counts it. */
export const progressText = (p) => (p.totalSteps ? `Step ${p.step + 1} of ${p.totalSteps}` : '—');

/** How many different approvers these requests wait on. */
export const approverCount = (items) => new Set(items.flatMap((p) => p.waitingOn.map((w) => w.userId))).size;

const people = (n, one, many) => `${n} ${n === 1 ? one : many}`;

/** What Notify All did, in one sentence. */
export function bulkMessage(r) {
  const parts = [
    r.sent ? `Sent to ${people(r.sent, 'person', 'people')}${r.emails ? `, ${r.emails} also by e-mail` : ''}.` : 'Nothing sent.',
  ];
  if (r.alreadyToday) parts.push(`${people(r.alreadyToday, 'person was', 'people were')} already reminded today.`);
  if (r.noSignIn) parts.push(`${people(r.noSignIn, 'person has', 'people have')} no sign-in to notify.`);
  return parts.join(' ');
}
