import { dualDate } from './format';

/** A shift period as the work-category history shows it, in BS: "1 Magh 2082 to 6 Mangsir 2083", "From 7 Mangsir
 * 2083" for the period still running, "Until …" when it has no start, and "Always" with neither. */
export function periodLabel(from, to) {
  const f = from ? dualDate(from).bsLong : null;
  const t = to ? dualDate(to).bsLong : null;
  if (f && t) return `${f} to ${t}`;
  if (f) return `From ${f}`;
  if (t) return `Until ${t}`;
  return 'Always';
}

/** The query for GET /shifts/assignments: only the filters that are set. */
export function workCategoryQuery({ branchId, orgUnitId, employeeId, history } = {}) {
  const q = {};
  if (branchId) q.branchId = branchId;
  if (orgUnitId) q.orgUnitId = orgUnitId;
  if (employeeId) q.employeeId = employeeId;
  if (history) q.history = 'true';
  return q;
}
