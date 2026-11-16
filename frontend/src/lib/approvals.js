/*
 * Approvals inbox helpers: bulk approval in batches the API accepts, and readable text for a request summary the
 * page has no dedicated renderer for (never raw JSON or ids).
 */

/**
 * HR's high-impact actions that wait for a second HR user (hajiri/people/change_requests.py HR_ACTION_TYPES): one
 * request type per kind, so each can have its own approval chain. The inbox words them like a profile change.
 */
export const HR_ACTION_LABEL = {
  promotion: 'Promotion',
  transfer: 'Transfer',
  designation_change: 'Designation change',
  grade_change: 'Grade change',
  manager_change: 'Manager change',
  employment_type_change: 'Employment type change',
  salary_revision: 'Salary revision note',
  confirmation: 'Confirmation',
  rehire: 'Rejoining',
  separation: 'Exit',
  termination: 'Termination',
  disciplinary_decision: 'Disciplinary decision',
  calibration_override: 'Calibration override',
};
export const HR_ACTION_COLOR = Object.fromEntries(
  Object.keys(HR_ACTION_LABEL).map((k) => [
    k,
    ['separation', 'termination', 'disciplinary_decision'].includes(k) ? 'red' : k === 'calibration_override' ? 'grape' : 'indigo',
  ]),
);
export const isHrAction = (objectType) => Object.prototype.hasOwnProperty.call(HR_ACTION_LABEL, objectType);

/** The most requests one bulk-approve call accepts (hajiri/workflow/serializers.py BulkApproveIn.ids). */
export const BULK_LIMIT = 200;

/**
 * Requests "Approve all" leaves out: each needs its own look (CLEAR LOG deletes a terminal's stored punches; exits,
 * terminations and disciplinary decisions end or mark someone's employment).
 */
export const NOT_IN_BULK = new Set([
  'device_command_request',
  'separation',
  'termination',
  'disciplinary_decision',
  // A BS calendar correction changes every company's calendar: its own look, by a platform administrator.
  'bs_calendar_correction',
]);

/**
 * Whether "Approve all" may include an inbox item: not one that needs its own look, and not a step the viewer would
 * decide for someone else (`override`), which needs its own reason.
 */
export function inBulk(item) {
  return !NOT_IN_BULK.has(item.objectType) && !item.override;
}

/**
 * Approve `ids` in batches of `size` through `send(batchIds)` (which resolves to {results: [{id, state} | {id, error}]}),
 * one batch after another. Never fails silently: every id ends up approved, failed (with the server's reason) or
 * not tried (a batch call itself failed, so it and the batches after it were not sent).
 * Returns {approved: [id], failed: [{id, error}], notTried: [id], error?}.
 */
export async function approveInBatches(ids, send, { size = BULK_LIMIT, onProgress } = {}) {
  const approved = [];
  const failed = [];
  for (let start = 0; start < ids.length; start += size) {
    const batch = ids.slice(start, start + size);
    let r;
    try {
      r = await send(batch);
    } catch (e) {
      return { approved, failed, notTried: ids.slice(start), error: e };
    }
    const seen = new Set();
    for (const x of r?.results ?? []) {
      seen.add(String(x.id));
      if (x.state) approved.push(String(x.id));
      else failed.push({ id: String(x.id), error: x.error || 'not approved' });
    }
    // An id the server did not report on is not approved: say so rather than count it as done.
    for (const id of batch) if (!seen.has(String(id))) failed.push({ id: String(id), error: 'no answer from the server' });
    onProgress?.(Math.min(start + size, ids.length), ids.length);
  }
  return { approved, failed, notTried: [] };
}

/** "salaryMin" / "salary_min" -> "Salary min". */
export function humanize(key) {
  const words = String(key)
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .replace(/[_-]+/g, ' ')
    .trim()
    .toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

const ID_KEY = /(^id$|Id$|_id$|^instance|^object)/;

/**
 * The readable fields of a summary with no dedicated renderer: plain values only, ids and nested objects left out,
 * at most `max` of them, as [label, value] pairs. `fmtDate` formats ISO dates for people (BS).
 */
export function summaryFields(summary, { max = 4, fmtDate = (d) => d } = {}) {
  if (!summary || typeof summary !== 'object') return [];
  const out = [];
  for (const [k, v] of Object.entries(summary)) {
    if (out.length >= max) break;
    if (v === null || v === undefined || v === '' || ID_KEY.test(k)) continue;
    if (typeof v === 'boolean') out.push([humanize(k), v ? 'Yes' : 'No']);
    else if (typeof v === 'number') out.push([humanize(k), v.toLocaleString('en-US')]);
    else if (typeof v === 'string') {
      if (/^[0-9a-f]{8}-[0-9a-f]{4}-/i.test(v)) continue; // a uuid is an id whatever its key
      out.push([humanize(k), /^\d{4}-\d{2}-\d{2}(T|$)/.test(v) ? fmtDate(v.slice(0, 10)) : v]);
    }
  }
  return out;
}
