/**
 * Managers and reporting (CH-7): the tabs, what the server's answer to a change means in words, and the upload file.
 */

export const REPORTING_TABS = [
  { value: 'with', label: 'With a manager' },
  { value: 'without', label: 'Without a manager' },
  { value: 'managers', label: 'Managers' },
];

export const UPLOAD_TEMPLATE = 'employee_code,manager_code,effective_from\n';

const people = (n) => `${n} ${n === 1 ? 'person' : 'people'}`;

/** The toast after a change: applied at once, or waiting for a second HR user (maker-checker). */
export function changeMessage(r) {
  if (!r) return '';
  if (r.pending) return `Sent for a second HR approval: ${people(r.people ?? 0)}. Nothing changes until it is approved.`;
  return `Manager changed for ${people(r.applied ?? 0)}.`;
}

/** The upload's rows with a problem, as "Row 3: unknown employee code" lines; the file-wide problems after them. */
export function uploadProblems(body) {
  const lines = (body?.rows ?? []).filter((r) => r.errors?.length).map((r) => `Row ${r.row}: ${r.errors.join(', ')}`);
  return [...lines, ...(body?.problems ?? [])];
}
