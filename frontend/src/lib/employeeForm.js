/*
 * Request bodies of the employee form (audit 04 §13 A1, A2). An edit sends only the fields that changed, and a field
 * that was emptied as null, so a save that changes nothing sends nothing and a value can be cleared. Placement (job,
 * branch, department, manager) and the exit date are not sent on an edit: they change through career events and
 * Exits, which keep them effective-dated and approved. A new employee sends what was filled in. PAN and bank account
 * are write-only: sent only when typed.
 */

/** Set when the employee is added; afterwards changed through career events (empora/employees/service.py). */
export const PLACEMENT_KEYS = ['designation', 'grade', 'employmentType', 'branchId', 'orgUnitId', 'managerId', 'workerCategoryId'];
// Only when the person is added: the parents then live under Family and the photo under Profile, edited there.
const CREATE_ONLY = ['fatherName', 'motherName', 'photo'];
const READ_ONLY_ON_EDIT = [...PLACEMENT_KEYS, ...CREATE_ONLY, 'exitDate'];
const WRITE_ONLY = ['pan', 'bankAccount'];

/** Rigo's hiring methods (docs/rigo-parity CH-2). */
export const HIRING_METHODS = [
  { value: 'free_competition', label: 'Free competition' },
  { value: 'direct_hire', label: 'Direct hire' },
  { value: 'referral', label: 'Referral' },
];

/** Why gender and date of birth are asked for when someone is added (the server says the same). */
export const REQUIRED_ON_CREATE = {
  gender: 'Choose the gender: the income tax rebate for women depends on it',
  dob: 'Enter the date of birth: the retirement date and the age rules depend on it',
};

/** Country codes for phone numbers; Nepal first, as the default. */
export const PHONE_CODES = [
  '+977',
  '+91',
  '+86',
  '+880',
  '+975',
  '+94',
  '+960',
  '+971',
  '+974',
  '+966',
  '+965',
  '+968',
  '+973',
  '+60',
  '+81',
  '+82',
  '+61',
  '+44',
  '+1',
];

/** "+977 9841000001" as its country code and number; a number without a code is Nepal's. */
export function splitPhone(v) {
  const text = String(v ?? '').trim();
  const code = [...PHONE_CODES].sort((a, b) => b.length - a.length).find((c) => text.startsWith(c));
  if (code) return { code, number: text.slice(code.length).trim() };
  return { code: '+977', number: text };
}

/** The stored phone: the code and the number, or nothing when no number is typed. */
export function joinPhone(code, number) {
  const n = String(number ?? '').trim();
  if (!n) return '';
  return n.startsWith('+') ? n : `${code || '+977'} ${n}`;
}

/** Departments for a branch: the branch's own units and those not tied to a branch (as Rigo's form narrows them). */
export function unitsForBranch(units, branchId) {
  if (!branchId) return units;
  return units.filter((u) => !u.branchId || u.branchId === branchId);
}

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
    civilStatus: e.civil_status ?? null,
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
    workerCategoryId: e.worker_category_id ?? null,
    contractEnd: e.contract_end ?? null,
    hiringMethod: e.hiring_method ?? null,
    hiringReference: e.hiring_reference ?? '',
    appointmentLetterNo: e.appointment_letter_no ?? '',
    appointmentLetterDate: e.appointment_letter_date ?? null,
    personalEmail: e.personal_email ?? '',
    personalPhone: e.personal_phone ?? '',
    workPhone: e.work_phone ?? '',
    workExtension: e.work_extension ?? '',
    workMobile: e.work_mobile ?? '',
    payMode: e.pay_mode ?? null,
    citCode: e.cit_code ?? '',
    citAmount: e.cit_amount ?? '',
    citRate: e.cit_rate ?? '',
  };
}

/** POST /employees: the fields that were filled in (the photo as its stored file). */
export function createBody(draft) {
  const out = {};
  for (const [k, v] of Object.entries(draft)) {
    if (k === 'photo') {
      if (v?.id) out.photoFileId = v.id;
    } else if (!blank(v)) out[k] = v;
  }
  return out;
}

/** The form's own check of the fields required when someone is added. */
export function missingOnCreate(draft) {
  const out = {};
  for (const [k, message] of Object.entries(REQUIRED_ON_CREATE)) if (blank(draft[k])) out[k] = message;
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
