/**
 * The Signing page's folders (pages/documents/SigningPage): pure rules over the requests sent to me (GET /esign/mine)
 * and, for HR, the company's requests (GET /esign/requests). One request can be both: the company sent it and I sign it.
 */

/** Folders in menu order. Every request is in exactly one of the first six, and in All. */
export const FOLDERS = [
  { id: 'action', label: 'Action required', empty: 'Nothing is waiting for your signature.' },
  { id: 'waiting', label: 'Waiting for others', empty: 'No document is waiting for someone else to sign.' },
  { id: 'drafts', label: 'Drafts', hrOnly: true, empty: 'No drafts. Send a document to start one.' },
  { id: 'completed', label: 'Completed', empty: 'No document has been signed by everyone yet.' },
  { id: 'declined', label: 'Declined', empty: 'No document was declined.' },
  { id: 'voided', label: 'Voided', empty: 'No document was voided.' },
  { id: 'all', label: 'All', empty: 'No documents yet.' },
];

export const FOLDER_IDS = FOLDERS.map((f) => f.id);

/** Folders this person sees: Drafts only for HR. */
export const foldersFor = (isHr) => FOLDERS.filter((f) => isHr || !f.hrOnly);

/**
 * One list from both sources, by id. A row carries `received` (sent to me to sign; it has `me`) and `sent` (one of
 * the company's requests, which HR manages). The received copy wins on shared fields: only it has `me`.
 */
export function mergeRequests(mine = [], sent = []) {
  const byId = new Map();
  for (const r of sent ?? []) byId.set(r.id, { ...r, me: r.me ?? null, received: false, sent: true });
  for (const r of mine ?? []) {
    const had = byId.get(r.id);
    byId.set(r.id, { ...(had ?? {}), ...r, received: true, sent: !!had });
  }
  return [...byId.values()];
}

/** Whether it is my turn to sign this one. */
export const isMyTurn = (r) => !!(r.received && r.status === 'sent' && r.me?.myTurn);

/** The one folder (besides All) a request is in. */
export function folderOf(r) {
  if (isMyTurn(r)) return 'action';
  switch (r.status) {
    case 'draft':
      return 'drafts';
    case 'sent':
      // Out for signing and not my turn: I signed already, someone signs before me, or HR waits on the signers.
      return 'waiting';
    case 'completed':
      return 'completed';
    case 'declined':
      return 'declined';
    case 'voided':
      return 'voided';
    default:
      return null;
  }
}

export const inFolder = (r, folder) => folder === 'all' || folderOf(r) === folder;

/** Received / Sent / All: which side of the request the list shows. */
export function byDirection(rows, direction) {
  if (direction === 'received') return rows.filter((r) => r.received);
  if (direction === 'sent') return rows.filter((r) => r.sent);
  return rows;
}

/** {folderId: count} for every folder, All included. */
export function folderCounts(rows) {
  const out = Object.fromEntries(FOLDER_IDS.map((id) => [id, 0]));
  for (const r of rows) {
    const f = folderOf(r);
    if (f) out[f] += 1;
    out.all += 1;
  }
  return out;
}

/** The folder to open without ?folder=: Action required when something waits for me; else Waiting (HR without an
 * employee record never signs) or All. */
export function defaultFolder(counts, { isHr = false, employee = true } = {}) {
  if (counts.action > 0) return 'action';
  if (isHr && !employee) return 'waiting';
  return 'all';
}

/** A ?folder= value, or null when it is not one of ours (or Drafts for a non-HR person). */
export function parseFolder(value, isHr) {
  return foldersFor(isHr).some((f) => f.id === value) ? value : null;
}

/** The date a row is listed by: when it was sent, or created for a draft. */
export const listedAt = (r) => r.sentAt ?? r.createdAt ?? null;

/** Due before today and still out for signing. `today` is yyyy-mm-dd (lib/format todayNpt). */
export const isOverdue = (r, today) => !!(r.dueOn && r.status === 'sent' && r.dueOn < today);

/** Rows of a folder matching the search (title), sorted 'newest' | 'oldest' | 'due' (soonest first, none last). */
export function visibleRows(rows, { folder = 'all', search = '', sort = 'newest' } = {}) {
  const term = search.trim().toLowerCase();
  const out = rows.filter((r) => inFolder(r, folder) && (!term || (r.title ?? '').toLowerCase().includes(term)));
  const at = (r) => listedAt(r) ?? '';
  if (sort === 'oldest') out.sort((a, b) => at(a).localeCompare(at(b)));
  else if (sort === 'due')
    out.sort((a, b) => {
      if (a.dueOn && b.dueOn && a.dueOn !== b.dueOn) return a.dueOn.localeCompare(b.dueOn);
      if (!!a.dueOn !== !!b.dueOn) return a.dueOn ? -1 : 1;
      return at(b).localeCompare(at(a));
    });
  else out.sort((a, b) => at(b).localeCompare(at(a)));
  return out;
}

/** "Rita, Hari +2": the first two signers' names and how many more. */
export function signerNames(r, max = 2) {
  const names = (r.signers ?? []).map((s) => s.name).filter(Boolean);
  if (names.length <= max) return names.join(', ');
  return `${names.slice(0, max).join(', ')} +${names.length - max}`;
}
