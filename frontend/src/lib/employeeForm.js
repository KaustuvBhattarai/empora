/*
 * Request bodies of the employee form (audit 04 §13 A1, A2). An edit sends only the fields that changed, and a field
 * that was emptied as null, so a save that changes nothing sends nothing and a value can be cleared. Placement (job,
 * branch, department, manager) and the exit date are not sent on an edit: they change through career events and
 * Exits, which keep them effective-dated and approved. A new employee sends what was filled in. PAN and bank account
 * are write-only: sent only when typed.
 */

/** Set when the employee is added; afterwards changed through career events (hajiri/employees/service.py). */
export const PLACEMENT_KEYS = ['designation', 'grade', 'employmentType', 'branchId', 'orgUnitId', 'managerId'];
const READ_ONLY_ON_EDIT = [...PLACEMENT_KEYS, 'exitDate'];
const WRITE_ONLY = ['pan', 'bankAccount'];

const blank = (v) => v === undefined || v === null || (typeof v === 'string' && v.trim() === '');
const same = (a, b) => (blank(a) && blank(b)) || JSON.stringify(a) === JSON.stringify(b);

/** Weekly off days in one order, so picking the same days again is not a change. */
export const offDays = (v) => [...new Set((v ?? []).map(Number))].sort((a, b) => a - b);

/** The form's values for an employee as the API returns it (snake_case row). */
export function toForm(e) {
  return {
    empCode: e.emp_code,
    nameEn: e.name_en,
    nameNe: e.name_ne ?? '',
    gender: e.gender ?? null,
    dob: e.dob ?? null,
    maritalStatus: e.marital_status ?? null,
    joinDate: e.join_date ?? null,
    exitDate: e.exit_date ?? null,
    designation: e.designation ?? '',
    grade: e.grade ?? '',
    phone: e.phone ?? '',
    email: e.email ?? '',
    otEligible: !!e.ot_eligible,
    workFromHome: !!e.work_from_home,
    weeklyOffDays: offDays(e.weekly_off_days),
    regime: e.regime,
    ssfId: e.ssf_id ?? '',
    pfId: e.pf_id ?? '',
    citId: e.cit_id ?? '',
    bankCode: e.bank_code ?? null,
    bankBranch: e.bank_branch ?? '',
    isResident: e.is_resident !== false,
    remoteAreaClass: e.remote_area_class ?? null,
    disability: !!e.disability,
    festivalMonth: e.festival_month ?? null,
    probationEnd: e.probation_end ?? null,
    branchId: e.branch_id ?? null,
    orgUnitId: e.org_unit_id ?? null,
    managerId: e.manager_id ?? null,
    employmentType: e.employment_type ?? 'regular',
    shiftId: e.shift_id ?? null,
    altCode: e.alt_code ?? '',
    businessUnit: e.business_unit ?? '',
    cluster: e.cluster ?? '',
    workLocation: e.work_location ?? '',
    jobLevel: e.job_level ?? '',
    jobLevelSince: e.job_level_since ?? null,
    functionalTitle: e.functional_title ?? '',
  };
}

/** POST /employees: the fields that were filled in. */
export function createBody(draft) {
  const out = {};
  for (const [k, v] of Object.entries(draft)) if (!blank(v)) out[k] = v;
  return out;
}

/** PATCH /employees/:id: what changed against `base` (toForm of the record), emptied fields as null. */
export function editBody(base, draft) {
  const out = {};
  for (const [k, v] of Object.entries(draft)) {
    if (READ_ONLY_ON_EDIT.includes(k)) continue;
    if (WRITE_ONLY.includes(k)) {
      if (!blank(v)) out[k] = v;
      continue;
    }
    if (!same(v, base[k])) out[k] = blank(v) ? null : v;
  }
  return out;
}
