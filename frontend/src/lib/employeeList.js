/*
 * The employees page's filters, request and download (docs/rigo-parity CH-4). Filters live in the URL (audit 03 §4),
 * so a number elsewhere (Insights, the group overview, a dashboard) opens the list showing exactly the people behind
 * it. Unit-tested in employeeList.test.js.
 */

/** Rigo's filters beyond status, branch and department: key in the URL and the API, and the chip's label. */
export const EXTRA_FILTERS = [
  { key: 'jobLevel', label: 'Level' },
  { key: 'designation', label: 'Job title' },
  { key: 'workerCategoryId', label: 'Job status' },
  { key: 'businessUnit', label: 'Unit' },
  { key: 'province', label: 'Region' },
  { key: 'workLocation', label: 'Location' },
  { key: 'cluster', label: 'Cluster' },
  { key: 'contractorId', label: 'Outsourced company' },
  { key: 'functionalTitle', label: 'Functional title' },
  { key: 'jobFamilyId', label: 'Job family' },
  { key: 'levelMismatch', label: "Level doesn't match title" },
  { key: 'gender', label: 'Gender' },
  { key: 'civilStatus', label: 'Marital status' },
];
/** The ones in the main filter bar; the rest are under "More filters". */
export const MAIN_FILTERS = ['jobLevel', 'designation', 'jobFamilyId', 'workerCategoryId'];

export const DEFAULTS = {
  search: '',
  status: 'active',
  branchId: '',
  orgUnitId: '',
  orgUnitOnly: false,
  joinedFrom: '',
  joinedTo: '',
  exitedFrom: '',
  exitedTo: '',
  activeOn: '',
  ...Object.fromEntries(EXTRA_FILTERS.map((x) => [x.key, ''])),
  // One page at a time, sorted on the server (UX-008, PERF-004). The column keys are the table's.
  sort: 'code',
  order: 'asc',
  page: 1,
};
export const STATUSES = ['active', 'retired', 'exited', 'all'];
// The job statuses that are not a worker category (CH-21): they go to the API as jobStatus.
export const JOB_STATUS_EXTRA = [
  { value: 'probation', label: 'Probation' },
  { value: 'unset', label: 'Not set' },
];
export const SORTS = { name: 'name', code: 'code', join: 'joined', left: 'left', status: 'status' };
export const PROVINCES = ['Koshi', 'Madhesh', 'Bagmati', 'Gandaki', 'Lumbini', 'Karnali', 'Sudurpashchim'];

const ISO = /^\d{4}-\d{2}-\d{2}$/;
const DATE_KEYS = ['joinedFrom', 'joinedTo', 'exitedFrom', 'exitedTo', 'activeOn'];

/** The list request for these filters: only well-formed values are sent, and status "all" sends no status. */
export function listParams(f, search, pageSize) {
  const p = {
    page: Math.max(1, Math.floor(f.page) || 1),
    pageSize,
    sort: SORTS[f.sort] ?? 'code',
    order: f.order === 'desc' ? 'desc' : 'asc',
  };
  if (search) p.search = search;
  if (f.status !== 'all') p.status = STATUSES.includes(f.status) ? f.status : 'active';
  if (f.branchId) p.branchId = f.branchId;
  if (f.orgUnitId) {
    p.orgUnitId = f.orgUnitId;
    if (f.orgUnitOnly) p.orgUnitOnly = 'true';
  }
  for (const k of DATE_KEYS) if (ISO.test(f[k] ?? '')) p[k] = f[k];
  for (const { key } of EXTRA_FILTERS) {
    const v = String(f[key] ?? '').trim();
    if (key === 'levelMismatch') {
      if (v === 'true') p[key] = 'true';
    } else if (v) p[key] = v;
  }
  if (JOB_STATUS_EXTRA.some((x) => x.value === p.workerCategoryId)) {
    p.jobStatus = p.workerCategoryId;
    delete p.workerCategoryId;
  }
  return p;
}

/** The "More filters" in use, for the button's count. */
export function moreInUse(f) {
  return EXTRA_FILTERS.filter((x) => !MAIN_FILTERS.includes(x.key) && String(f[x.key] ?? '').trim()).length;
}

// What each column of the table downloads (server/empora/employees/service.py EXPORT_COLUMNS).
const EXPORT_OF = {
  name: ['emp_code', 'name_en', 'name_ne', 'alt_code'],
  code: ['emp_code'],
  level: ['job_level', 'designation'],
  place: ['branch', 'department'],
  category: ['worker_category'],
  join: ['joined_bs', 'join_date'],
  left: ['left_bs', 'exit_date'],
  status: ['status'],
  unitLocation: ['business_unit', 'work_location'],
  regionCluster: ['province', 'cluster'],
  functionalTitle: ['functional_title'],
  employmentType: ['employment_type'],
};

/** The download's columns for the columns shown, in their order (the server keeps the employee code first). */
export function exportColumns(shownKeys) {
  return [...new Set((shownKeys ?? []).flatMap((k) => EXPORT_OF[k] ?? []))].join(',');
}

/** The status word of a row: someone who left by retirement is Retired. */
export function statusOf(r) {
  return r.retired ? 'retired' : r.status;
}
