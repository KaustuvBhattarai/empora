/**
 * Settings › Data import (docs/rigo-parity EV-1 to EV-3, PS-7): Rigo's three steps, Upload, Verify and Import. What the
 * page shows and sends, kept pure so it is unit-tested (dataImport.test.js).
 */

/** The three steps, as Rigo names them. */
export const STEPS = ['Upload', 'Verify', 'Import'];

/** A job's status as a dot and a word. */
const JOB_STATUS = {
  uploaded: { tone: 'info', label: 'Uploaded' },
  verified: { tone: 'info', label: 'Checked' },
  submitted: { tone: 'warning', label: 'Waiting for approval' },
  imported: { tone: 'success', label: 'Imported' },
  cancelled: { tone: 'neutral', label: 'Cancelled' },
};

/** A row's status as a dot and a word. */
const ROW_STATUS = {
  ok: { tone: 'success', label: 'OK' },
  issue: { tone: 'danger', label: 'Issue' },
  unchanged: { tone: 'neutral', label: 'No change' },
  applied: { tone: 'success', label: 'Imported' },
  skipped: { tone: 'neutral', label: 'Not imported' },
};

export function jobStatus(status) {
  return JOB_STATUS[status] ?? { tone: 'neutral', label: status ?? '—' };
}

export function rowStatus(status) {
  return ROW_STATUS[status] ?? { tone: 'neutral', label: status ?? '—' };
}

/** Which step a job is at: 1 (verify) while open, 2 (import) once imported; 0 with no job. */
export function stepOf(job) {
  if (!job) return 0;
  return job.status === 'imported' ? 2 : 1;
}

/** Rigo's Selective Data Import categories. */
export const SELECTIVE_CATEGORIES = [
  { value: 'personal', label: 'Personal Information' },
  { value: 'accounts', label: 'Employee AC and Taxes' },
  { value: 'fixed_income', label: 'Fixed Income' },
];

/** Kinds whose sheet holds dates and only asks which calendar they are in (Rigo's history imports, family and trainings). */
export const DATED_KINDS = ['transfer_history', 'status_history', 'level_history', 'grade_history', 'pay_history', 'family', 'trainings'];

/** The headings the cards sit under, in Rigo's order. */
export const KIND_GROUPS = ['Employees', 'History', 'Structure'];

/** Kinds by their group, groups in order, empty groups left out. */
export function groupKinds(kinds) {
  const out = KIND_GROUPS.map((g) => ({ group: g, kinds: (kinds ?? []).filter((k) => (k.group ?? 'Employees') === g) }));
  return out.filter((g) => g.kinds.length);
}

export const DATE_SYSTEMS = [
  { value: 'ad', label: 'AD dates' },
  { value: 'bs', label: 'BS dates' },
];

/** The options of each kind as the page keeps them before a template download or an upload. */
export function defaultOptions(kind) {
  switch (kind) {
    case 'basic':
      return { dateSystem: 'ad', employees: 'active' };
    case 'selective':
      return { category: 'personal', fields: [], dateSystem: 'ad' };
    case 'pay':
      return { dateSystem: 'ad', heads: [], reason: '', branchId: '', orgUnitId: '', categoryId: '', level: '' };
    default:
      return DATED_KINDS.includes(kind) ? { dateSystem: 'ad' } : {};
  }
}

const trimmed = (v) => (typeof v === 'string' ? v.trim() : v);

/** The options sent with an upload: only what the kind reads, blanks left out. */
export function uploadOptions(kind, o) {
  switch (kind) {
    case 'basic':
      return { dateSystem: o.dateSystem, employees: o.employees };
    case 'selective':
      return { category: o.category, fields: [...(o.fields ?? [])], dateSystem: o.dateSystem };
    case 'pay': {
      const out = { dateSystem: o.dateSystem, heads: [...(o.heads ?? [])] };
      if (trimmed(o.reason)) out.reason = trimmed(o.reason);
      return out;
    }
    default:
      return DATED_KINDS.includes(kind) ? { dateSystem: o.dateSystem ?? 'ad' } : {};
  }
}

/** The template's query: the upload options as text, and for pay the filters that pre-fill it. */
export function templateQuery(kind, o) {
  const q = {};
  for (const [k, v] of Object.entries(uploadOptions(kind, o))) {
    if (Array.isArray(v)) {
      if (v.length) q[k] = v.join(',');
    } else if (v !== undefined && v !== null && v !== '') q[k] = v;
  }
  if (kind === 'pay') {
    for (const k of ['branchId', 'orgUnitId', 'categoryId', 'level']) if (trimmed(o[k])) q[k] = trimmed(o[k]);
    delete q.reason;
  }
  return q;
}

/** Why a template cannot be downloaded or a sheet uploaded yet (null: it can). */
export function missingChoice(kind, o) {
  if (kind === 'selective' && !(o.fields ?? []).length) return 'Choose the fields to import first.';
  return null;
}

export function templateFilename(kind) {
  const named = { basic: 'employee-basic-info', accounts: 'account-and-codes', selective: 'selective-import', pay: 'pay-information' };
  return `${named[kind] ?? String(kind).replace(/_/g, '-')}.xlsx`;
}

const SHEET = /\.(csv|xlsx)$/i;
export const MAX_BYTES = 5 * 1024 * 1024;

/** What is wrong with a file before it is sent (null: nothing). */
export function fileProblem(file) {
  if (!file) return 'Choose a file.';
  if (/\.xls$/i.test(file.name)) return 'This is an old Excel file (.xls). Save it as .xlsx or CSV and upload that.';
  if (!SHEET.test(file.name)) return 'Upload the sheet as .xlsx or CSV.';
  if (file.size > MAX_BYTES) return 'The file is larger than 5 MB. Split it into smaller files.';
  if (file.size === 0) return 'The file is empty.';
  return null;
}

/** The import button: what it does for this job (null: nothing to do). */
export function importAction(job) {
  if (!job || !job.canApply) return null;
  if (job.status === 'submitted') return { label: `Approve and import ${job.ok} ${job.ok === 1 ? 'row' : 'rows'}`, approve: true };
  if (!job.ok) return null;
  if (!job.partial && job.issues) return null;
  if (job.issues) return { label: `Import ${job.ok} valid ${job.ok === 1 ? 'row' : 'rows'}`, approve: false };
  return { label: `Import ${job.ok} ${job.ok === 1 ? 'row' : 'rows'}`, approve: false };
}

/** A line under the counts saying what happens next. */
export function nextStepText(job) {
  if (!job) return '';
  if (job.status === 'imported') return `${job.applied} ${job.applied === 1 ? 'row was' : 'rows were'} imported.`;
  if (job.status === 'cancelled') return 'This import was cancelled. Nothing was imported.';
  if (job.status === 'submitted')
    return job.mine
      ? 'Sent for approval: another user checks the rows and imports them.'
      : 'Uploaded by someone else and waiting for your approval. Check the rows, then import them.';
  if (!job.ok && !job.issues) return 'Every row is what Empora already has: nothing to import.';
  if (!job.ok) return 'No row can be imported yet. Correct the sheet, cancel this import and upload it again.';
  if (job.issues && !job.partial)
    return 'Every row must be correct before anything is imported. Correct the sheet, cancel this import and upload it again.';
  if (job.issues) return 'Rows with an issue are left out. Correct them later in a new sheet, or import the valid rows now.';
  return 'Every row is ready. Nothing is saved until you import.';
}

/** The rows filter of the verify table (Rigo's Total, OK, Issues). */
export function rowFilters(job) {
  const out = [
    { value: 'all', label: `Total ${job?.total ?? 0}` },
    { value: 'ok', label: `OK ${job?.status === 'imported' ? (job?.applied ?? 0) : (job?.ok ?? 0)}` },
    { value: 'issues', label: `Issues ${job?.issues ?? 0}` },
  ];
  if (job?.unchanged) out.push({ value: 'unchanged', label: `No change ${job.unchanged}` });
  return out;
}

/** One change as a line: "Bank account: •••• 0123 → •••• 4433". */
export function changeText(c) {
  const from = c.from === null || c.from === undefined || c.from === '' ? 'blank' : c.from;
  const to = c.to === null || c.to === undefined || c.to === '' ? 'blank' : c.to;
  return `${c.label}: ${from} → ${to}`;
}
