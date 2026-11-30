/** Overtime types, start and end times and HR assign (AT-17), with Rigo's names (Overtime Types, Assign Overtime). */

const toMin = (hhmm) => Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3, 5));

/** Minutes from start to end ('HH:MM'); an end before the start is the next morning. 0 when either is missing or equal. */
export function timeSpan(start, end) {
  if (!/^\d{2}:\d{2}/.test(start ?? '') || !/^\d{2}:\d{2}/.test(end ?? '')) return 0;
  return (((toMin(end) - toMin(start)) % 1440) + 1440) % 1440;
}

/** '18:00 to 20:00' from the API's times ('18:00:00'), or '' without them. */
export function timeRange(start, end) {
  return start && end ? `${start.slice(0, 5)} to ${end.slice(0, 5)}` : '';
}

/** Rigo's tag for who started it: HR's assignment, approved without the chain, is "Admin". */
export const initiatedBy = (r) => (r?.assigned ? 'Admin' : 'Request');

/** A type in a select: 'Festival Overtime (× 2)'. */
export const typeOption = (t) => ({ value: t.id, label: `${t.name} (× ${t.multiplier})` });

/** The list filters the API takes, empty ones left out (type, employee, branch, department). */
export function otFilters(f) {
  const out = {};
  if (f.type) out.otTypeId = f.type;
  if (f.employee) out.employeeId = f.employee;
  if (f.branch) out.branchId = f.branch;
  if (f.unit) out.orgUnitId = f.unit;
  return out;
}

/** A per-person result list ({employeeId, id} or {employeeId, error}) as counts and the reasons of the refused. */
export function resultSummary(results, nameOf) {
  const refused = results.filter((x) => x.error);
  return { done: results.length - refused.length, refused: refused.map((x) => `${nameOf(x.employeeId)}: ${x.error}`) };
}

/** A new type's code from its name, as the server makes it: 'Festival Overtime' -> 'FESTIVAL_OVERTIME'. */
export function codeFromName(name) {
  const code = (name ?? '')
    .toUpperCase()
    .replace(/[^A-Z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 30);
  if (!code) return '';
  return /^[A-Z]/.test(code) ? code : `OT_${code}`.slice(0, 30);
}
