/*
 * Acting and deputation (CH-9), as RigoHR's Acting Employees and Employees on Deputation: the form, what it sends,
 * and the status words.
 */
import { todayNpt } from './format';

/** The form for a new assignment, or for one waiting for approval (`a`, a row of the list). */
export function assignmentForm(a, employeeId) {
  if (a) {
    return {
      emp: a.employee_id,
      kind: a.kind,
      designationId: a.designation_id ?? null,
      branchId: a.branch_id ?? null,
      orgUnitId: a.org_unit_id ?? null,
      start: a.start_date,
      end: a.end_date,
      note: a.note ?? '',
      reason: a.reason ?? '',
      jobLevel: a.job_level ?? '',
      letterNo: a.letter_no ?? '',
      file: a.file ?? null,
      commuteDays: a.commute_days ?? null,
    };
  }
  return {
    emp: employeeId ?? null,
    kind: 'acting',
    designationId: null,
    branchId: null,
    orgUnitId: null,
    start: todayNpt(),
    end: null,
    note: '',
    reason: '',
    jobLevel: '',
    letterNo: '',
    file: null,
    commuteDays: null,
  };
}

/** Whether the form can be saved: a person, both dates, and the position (acting) or a place (deputation). */
export function assignmentReady(f) {
  if (!f.emp || !f.start || !f.end || f.end < f.start) return false;
  return f.kind === 'acting' ? !!f.designationId : !!(f.branchId || f.orgUnitId);
}

/** The body the API takes (without the employee and kind, which a change cannot alter). */
export function assignmentBody(f) {
  const t = (v) => (v ?? '').trim() || null;
  return {
    startDate: f.start,
    endDate: f.end,
    note: t(f.note),
    reason: t(f.reason),
    letterNo: t(f.letterNo),
    fileId: f.file?.id ?? null,
    ...(f.kind === 'acting'
      ? { designationId: f.designationId, jobLevel: t(f.jobLevel) }
      : { branchId: f.branchId, orgUnitId: f.orgUnitId, commuteDays: f.commuteDays ?? null }),
  };
}

const STATUS = {
  pending: { tone: 'warning', label: 'Waiting' },
  active: { tone: 'success', label: 'Current' },
  ended: { tone: 'neutral', label: 'Ended' },
  cancelled: { tone: 'neutral', label: 'Cancelled' },
  declined: { tone: 'danger', label: 'Declined' },
};

/** The status of a row as dot and word; a current one whose early end waits for approval says so. */
export function assignmentStatus(r) {
  if (r.status === 'active' && r.end_request) return { tone: 'warning', label: r.end_request.cancel ? 'Cancel waiting' : 'End waiting' };
  return STATUS[r.status] ?? { tone: 'neutral', label: r.status };
}
