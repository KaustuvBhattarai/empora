/*
 * Mass events (EV-16), as RigoHR's Mass Events: one position change or transfer for many employees. The categories and
 * events offered, the values each event asks for on a row, the batch states, the body sent to the server and the
 * messages the server puts on rows it refuses.
 */

export const CATEGORIES = [
  { value: 'position', label: 'Position change' },
  { value: 'transfer', label: 'Transfer' },
];

export const KINDS = [
  { value: 'promotion', label: 'Promotion', category: 'position' },
  { value: 'designation_change', label: 'Designation change', category: 'position' },
  { value: 'grade_change', label: 'Grade change', category: 'position' },
  { value: 'employment_type_change', label: 'Employment type change', category: 'position' },
  { value: 'confirmation', label: 'Confirmation', category: 'position' },
  { value: 'level_change', label: 'Level change', category: 'position' },
  { value: 'functional_title_change', label: 'Functional title change', category: 'position' },
  { value: 'status_change', label: 'Status change', category: 'position' },
  { value: 'transfer', label: 'Transfer', category: 'transfer' },
  { value: 'manager_change', label: 'Manager change', category: 'transfer' },
  { value: 'unit_transfer', label: 'Unit transfer', category: 'transfer' },
  { value: 'location_transfer', label: 'Location transfer', category: 'transfer' },
];

/** The values a row of each event takes (the same as the single event's form). */
const FIELDS = {
  promotion: ['designationId', 'grade'],
  designation_change: ['designationId'],
  grade_change: ['grade'],
  employment_type_change: ['employmentType'],
  confirmation: [],
  transfer: ['branchId', 'orgUnitId', 'managerId'],
  manager_change: ['managerId'],
  level_change: ['jobLevel'],
  functional_title_change: ['functionalTitle'],
  status_change: ['workerCategoryId'],
  unit_transfer: ['businessUnit'],
  location_transfer: ['workLocation'],
};

const STATUS = {
  draft: { label: 'Draft', tone: 'neutral' },
  pending: { label: 'Waiting for approval', tone: 'warning' },
  applied: { label: 'Applied', tone: 'success' },
  declined: { label: 'Declined', tone: 'danger' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
};

export function kindsOf(category) {
  return KINDS.filter((k) => k.category === category);
}

export function categoryOf(kind) {
  return KINDS.find((k) => k.value === kind)?.category ?? 'position';
}

export function fieldsOf(kind) {
  return FIELDS[kind] ?? [];
}

export function batchStatus(s) {
  return STATUS[s] ?? { label: s ?? '—', tone: 'neutral' };
}

/** A new mass event, or the editor's copy of a saved one. */
export function batchForm(b) {
  if (!b) return { id: null, kind: 'transfer', reason: '', effectiveDate: null, rows: [] };
  return {
    id: b.id,
    kind: b.kind,
    reason: b.reason ?? '',
    effectiveDate: b.effectiveDate,
    rows: (b.rows ?? []).map((r) => ({
      key: r.id,
      employeeId: r.employeeId,
      name: r.name,
      code: r.code,
      details: r.details ?? {},
      note: r.note ?? '',
      file: r.file ?? null,
    })),
  };
}

/** Add an employee once; a later pick of the same person changes nothing. */
export function addRow(rows, emp) {
  if (!emp?.id || rows.some((r) => r.employeeId === emp.id)) return rows;
  return [...rows, { key: emp.id, employeeId: emp.id, name: emp.name, code: emp.code, details: {}, note: '', file: null }];
}

/** The body the server takes: only the values the event uses, empty ones left out. */
export function batchBody(f) {
  const keep = fieldsOf(f.kind);
  return {
    kind: f.kind,
    effectiveDate: f.effectiveDate,
    ...(f.reason?.trim() ? { reason: f.reason.trim() } : {}),
    rows: f.rows.map((r) => ({
      employeeId: r.employeeId,
      details: Object.fromEntries(
        Object.entries(r.details ?? {}).filter(([k, v]) => keep.includes(k) && v !== null && v !== undefined && v !== ''),
      ),
      ...(r.note?.trim() ? { note: r.note.trim() } : {}),
      ...(r.file ? { fileId: r.file.id } : {}),
    })),
  };
}

/** {employeeId: message} from the server's refusal (issues name the employee, or the row's position). */
export function rowMessages(issues, rows) {
  const out = {};
  for (const i of issues ?? []) {
    const id = i.employeeId ?? (Array.isArray(i.path) && i.path[0] === 'rows' ? rows[i.path[1]]?.employeeId : null);
    if (id && !out[id]) out[id] = i.message;
  }
  return out;
}

/** Whether the header is complete enough to save: an event and a date. */
export function canSave(f) {
  return !!f.kind && !!f.effectiveDate;
}

/**
 * The reason of a mass event as the catalogue offers it (AD-13): the choices for the event, which one the saved text
 * is, and whether one must be chosen before submitting (the event has reasons). Without reasons it is typed.
 */
export function batchReason(f, reasons) {
  const options = (reasons ?? []).filter((r) => r.active !== false).map((r) => ({ value: r.id, label: r.text }));
  const text = (f.reason ?? '').trim().toLowerCase();
  return {
    options,
    required: options.length > 0,
    selected: options.find((o) => o.label.trim().toLowerCase() === text)?.value ?? null,
  };
}

/** Whether a mass event can be submitted: saveable, with employees and, when the event has reasons, one chosen. */
export function canSubmit(f, reason) {
  return canSave(f) && f.rows.length > 0 && (!reason?.required || !!reason.selected);
}
