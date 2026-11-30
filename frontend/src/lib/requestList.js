/** The company-wide request list (Rigo's request lists, PP-17): its states and the query it sends. */

export const REQUEST_STATES = [
  { value: 'pending', label: 'Pending' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'posted', label: 'Posted' },
  { value: 'all', label: 'All' },
];

/** Only the filters that are set, as the API names them. */
export function requestQuery(f) {
  const q = { state: f.state || 'all' };
  for (const k of ['type', 'from', 'to', 'branchId', 'orgUnitId', 'employeeId']) if (f[k]) q[k] = f[k];
  return q;
}
