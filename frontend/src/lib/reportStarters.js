/**
 * Starting reports of the report builder: a ready definition on one dataset, offered when the user can see that
 * dataset. "Pay master" is Rigo's Employee Pay Report (Employee Pay Master): the default columns Employee Name, EID,
 * EIN, Gender and Tax status, then the placement and every pay head of the salary assignments in force.
 */
export const STARTERS = [
  {
    key: 'pay-master',
    label: 'Pay master',
    dataset: 'salary_assignments',
    columns: (ds) => [
      'name',
      'emp_code',
      'ein',
      'gender',
      'tax_status',
      'designation',
      'job_level',
      'branch',
      'department',
      ...ds.columns.filter((c) => c.key.startsWith('pay_')).map((c) => c.key),
    ],
  },
];

/** The builder definition of a starter on its dataset (at most 30 columns, only ones the dataset has), or null. */
export function starterDefinition(starter, datasets) {
  const ds = datasets?.find((d) => d.key === starter?.dataset);
  if (!ds) return null;
  const known = new Set(ds.columns.map((c) => c.key));
  const columns = [...new Set(starter.columns(ds))].filter((k) => known.has(k)).slice(0, 30);
  return { dataset: ds.key, columns, filters: [], sort: null, includeExited: false };
}
