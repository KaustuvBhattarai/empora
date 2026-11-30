/*
 * Notices management (docs/rigo-parity EV-12): Rigo's states, send-to options and mediums, the request a composer
 * sends, and the small Markdown subset a notice's text may use. Unit-tested in notices.test.js.
 */

/** Rigo's tabs, in its order: the state of a notice. */
export const STATES = [
  { value: 'draft', label: 'Draft', tone: 'neutral' },
  { value: 'published', label: 'Published', tone: 'success' },
  { value: 'unpublished', label: 'Unpublished', tone: 'warning' },
];

/** Who a notice is for (HR): everyone, or several of one kind. */
export const AUDIENCES = [
  { value: 'all', label: 'Everyone' },
  { value: 'branch', label: 'Branches' },
  { value: 'department', label: 'Departments' },
  { value: 'user_group', label: 'User groups' },
  { value: 'level', label: 'Levels' },
  { value: 'employees', label: 'Employees' },
];

/** The mediums besides the in-app notice, which every notice has. */
export const MEDIUMS = [
  { value: 'email', label: 'Office e-mail' },
  { value: 'personal_email', label: 'Personal e-mail' },
  { value: 'sms', label: 'SMS' },
  { value: 'push', label: 'Phone notification' },
];

export function mediumText(channels) {
  const names = (channels ?? []).map((c) => MEDIUMS.find((m) => m.value === c)?.label ?? c);
  return ['In-app', ...names].join(', ');
}

/** The body a composer posts or saves: the targets only for a kind that has them, the mediums and file for HR. */
export function noticeRequest(f, { isHr, status }) {
  const body = {
    title: f.title.trim(),
    body: f.body.trim(),
    audienceKind: isHr ? f.audienceKind : 'reports',
    pinned: !!f.pinned,
    requiresAck: !!f.requiresAck,
    expiresOn: f.expiresOn || null,
  };
  if (isHr) {
    if (f.audienceKind !== 'all') body.audienceIds = f.audienceIds ?? [];
    body.channels = f.channels ?? [];
    body.fileId = f.file?.id ?? null;
    body.popup = !!f.popup;
    if (f.popup && f.popupUntil) body.popupUntil = f.popupUntil;
    // The pop-up's images for wide screens and phones (EV-19).
    if (f.popup) {
      body.popupImageWebId = f.popupImageWeb?.id ?? null;
      body.popupImageMobileId = f.popupImageMobile?.id ?? null;
    }
    body.status = status;
  }
  return body;
}

/** What is missing before a notice can be saved or published, or null. */
export function noticeMissing(f, isHr) {
  if (!f.title.trim()) return 'Add a subject';
  if (!f.body.trim()) return 'Write the notice';
  if (isHr && f.audienceKind !== 'all' && !(f.audienceIds ?? []).length) return 'Choose who it is for';
  return null;
}

// ---------------------------------------------------------------- the Markdown subset

const INLINE = /(\*\*[^*\n]+\*\*|\*[^*\n]+\*|_[^_\n]+_|\[[^\]\n]+\]\(https?:\/\/[^\s)]+\))/g;

/** Bold (**x**), italic (*x* or _x_) and links to http(s) pages ([text](https://…)); everything else is text. */
export function inlineParts(text) {
  const out = [];
  let last = 0;
  for (const m of text.matchAll(INLINE)) {
    if (m.index > last) out.push({ t: 'text', v: text.slice(last, m.index) });
    const s = m[0];
    if (s.startsWith('**')) out.push({ t: 'b', v: s.slice(2, -2) });
    else if (s.startsWith('[')) {
      const [, label, href] = /^\[([^\]]+)\]\((.+)\)$/.exec(s);
      out.push({ t: 'a', v: label, href });
    } else out.push({ t: 'i', v: s.slice(1, -1) });
    last = m.index + s.length;
  }
  if (last < text.length) out.push({ t: 'text', v: text.slice(last) });
  return out;
}

/** Paragraphs (lines kept), bulleted lists (- or *) and numbered lists (1.), each with its inline parts. */
export function noticeBlocks(text) {
  const blocks = [];
  let cur = null;
  for (const raw of String(text ?? '').split('\n')) {
    const line = raw.trimEnd();
    const bullet = /^\s*[-*]\s+(.*)$/.exec(line);
    const number = /^\s*\d+[.)]\s+(.*)$/.exec(line);
    if (bullet || number) {
      const type = bullet ? 'ul' : 'ol';
      if (cur?.type !== type) blocks.push((cur = { type, items: [] }));
      cur.items.push(inlineParts((bullet ?? number)[1]));
    } else if (!line.trim()) {
      cur = null;
    } else {
      if (cur?.type !== 'p') blocks.push((cur = { type: 'p', lines: [] }));
      cur.lines.push(inlineParts(line));
    }
  }
  return blocks;
}

/** The sign-in pop-up's image address (EV-19): `size` is web or mobile; the server falls back to the other one. */
export function popupImageUrl(id, size) {
  return `/api/v1/engage/announcements/${id}/popup-image/${size}`;
}
