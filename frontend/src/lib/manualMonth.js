/** Manual attendance record (AT-21): Rigo's Manual Attendance Record fields. */

export const MANUAL_DAY_FIELDS = [
  { key: 'deductedDays', label: 'Deducted days', required: true },
  { key: 'presentDays', label: 'Present days' },
  { key: 'paidLeaveDays', label: 'Paid leave days' },
  { key: 'unpaidLeaveDays', label: 'Unpaid leave days' },
  { key: 'absentDays', label: 'Absent days' },
];

/** Pay days = Month days - Deducted days (never below 0, two decimals). */
export function manualPayDays(monthDays, deducted) {
  const d = Number(deducted);
  const pay = Number(monthDays) - (Number.isFinite(d) ? d : 0);
  return Math.max(0, Math.round(pay * 100) / 100);
}
