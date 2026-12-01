/**
 * Pure helpers for writing a document to sign (DocumentWorkspace): placeholder chips in the editor and the plain
 * {{key}} tokens the server reads, places to sign alone in their own paragraph, the request body, the compose
 * result's places turned into signers' fields, and the unsaved draft in the browser. No DOM: unit-tested in Node.
 */
import { adToBs, BS_MONTH_NAMES_EN } from '../../lib/bs-calendar';

/** A placeholder or place in text: {{employee.name}}, {{input.salary}}, {{sign.company}} (as the server reads it). */
export const TOKEN_RE = /\{\{\s*([a-z0-9_.]+)\s*\}\}/g;
const PLACE_RE = /^(sign|name|date|initials)\.(company|recipient)$/;

/** Places to sign: {{<kind>.<who>}}, except initials for the company (the server has none). */
export const isPlace = (key) => PLACE_RE.test(key) && key !== 'initials.company';

/** The company's logo as a picture in the text: {{company.logo}} (the letterhead's logo, else the company's). */
export const LOGO_KEY = 'company.logo';

/** Tokens that stand in a paragraph of their own: places to sign and the logo. */
export const ownParagraph = (key) => isPlace(key) || key === LOGO_KEY;

/** 'place' (a box to sign), 'input' (one of this document's blanks) or 'detail' (filled in from Empora). */
export const tokenKind = (key) => (isPlace(key) ? 'place' : key.startsWith('input.') ? 'input' : 'detail');

const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

/**
 * A token as the editor shows it: a chip that cannot be edited letter by letter, only removed or moved whole.
 * `label`: the text shown, or {text, title, known} (resolveChip): a known value is shown tinted, an unknown one as a
 * short label; `title` (the full label) is the tooltip. What is shown never reaches the server (chipsToTokens).
 */
export function chipHtml(key, label) {
  const c = label && typeof label === 'object' ? label : { text: label };
  const title = c.title ? ` title="${esc(c.title)}"` : '';
  const known = c.known ? ' data-known="1"' : '';
  const state = c.state ? ` data-state="${esc(c.state)}"` : '';
  const place = isPlace(key) ? ` data-place="${esc(key.split('.')[0])}"` : '';
  const logo = c.logo ? ' data-logo="1"' : '';
  return `<span class="hj-tok"${title}${known}${state}${place}${logo} tabindex="0" role="button" data-token="${esc(key)}" data-kind="${tokenKind(key)}" contenteditable="false">${esc(c.text || key)}</span>`;
}

/** Short names for chips, where the full label is long ("Mr. / Ms. (from gender)" → "Mr./Ms."). */
export const SHORT_LABEL = {
  'employee.name': 'Name',
  'employee.first_name': 'First name',
  'employee.code': 'Emp. code',
  'employee.title': 'Mr./Ms.',
  'employee.email': 'Email',
  'employee.ein': 'EIN',
  'employee.dob': 'Birth date',
  'employee.dob_ad': 'Birth date (AD)',
  'employee.he_she': 'he/she',
  'employee.he_she_cap': 'He/She',
  'employee.his_her': 'his/her',
  'employee.him_her': 'him/her',
  'employee.permanent_address': 'Address',
  'employee.temporary_address': 'Temp. address',
  'employee.bank_account': 'Account no.',
  'manager.name': 'Manager',
  join_date: 'Joining date',
  join_date_ad: 'Joining date (AD)',
  exit_date: 'Last day',
  exit_date_ad: 'Last day (AD)',
  probation_end: 'Probation end',
  probation_end_ad: 'Probation end (AD)',
  service_period: 'Service',
  service_years: 'Years of service',
  'salary.gross': 'Salary',
  'salary.gross_words': 'Salary in words',
  'salary.annual': 'Annual salary',
  'salary.income_this_fy': 'Income this FY',
  'salary.income_last_fy': 'Income last FY',
  today: 'Today',
  today_ad: 'Today (AD)',
  'company.name': 'Company',
  'company.logo': 'Logo',
  'company.address': 'Company address',
  'company.email': 'Company email',
  'company.phone': 'Company phone',
  'company.website': 'Website',
  'signatory.name': 'Signatory',
  'signatory.title': 'Signatory title',
  ref_no: 'Ref no.',
  purpose: 'Purpose',
  addressed_to: 'Addressed to',
  'event.gross': 'New salary',
  'event.letter_number': 'Letter no.',
};
const PLACE_KIND_LABEL = { sign: 'signs', initials: 'initials', name: 'name', date: 'date' };
const SHORT_MAX = 22;

/**
 * A short name for a chip or a field: the known short name, else the label without its "(…)" note, cut to fit.
 * Places to sign read "Recipient signs", "Company date".
 */
export function shortLabel(key, label) {
  const m = PLACE_RE.exec(key ?? '');
  if (m && isPlace(key)) return `${m[2] === 'company' ? 'Company' : 'Recipient'} ${PLACE_KIND_LABEL[m[1]]}`;
  if (SHORT_LABEL[key]) return SHORT_LABEL[key];
  const base = String(label || (key ?? '').replace(/^(input|custom)\./, '').replace(/[._]/g, ' '))
    .replace(/\s*\([^)]*\)\s*/g, ' ')
    .replace(/\s+/g, ' ')
    .trim() || String(label || key || '');
  return base.length > SHORT_MAX ? `${base.slice(0, SHORT_MAX - 1).trimEnd()}…` : base;
}

/**
 * What a chip shows and its state: the value when the workspace knows it (the employee chosen, a blank filled in, a
 * detail typed for this document, the company's name), else a short label. `ctx`: {labels: {key: full label},
 * values (the document's values), inputs, employee: {name, code}, company: {name}, missing: token keys still to fill
 * in (toFill)}. Returns {text, title (full label and key), known, state}; state is 'place' (a place to sign),
 * 'filled' (value known), 'missing' (required, no value), 'optional' (a blank that may stay empty) or 'auto' (Empora
 * fills it in from the records when the PDF is made).
 */
export function resolveChip(key, ctx = {}) {
  const full = ctx.labels?.[key] ?? key;
  const short = shortLabel(key, full);
  const title = `${full} ({{${key}}})`;
  if (isPlace(key)) return { text: short, title, known: false, state: 'place' };
  // The logo is a picture, never "missing": shown as a thumbnail when there is one, else a grey "Logo".
  if (key === LOGO_KEY) return { text: 'Logo', title, known: false, state: ctx.logo ? 'auto' : 'optional', logo: !!ctx.logo };
  const vals = ctx.values ?? {};
  let v = null;
  let input = null;
  if (key.startsWith('input.')) {
    const k = key.slice(6);
    input = (ctx.inputs ?? []).find((i) => i.key === k) ?? null;
    v = vals[k] ?? input?.default ?? null;
    if (v && isDateType(input?.type)) v = dateLabel(v, input.type);
  } else if (vals[key] !== undefined && vals[key] !== null && String(vals[key]).trim()) {
    v = vals[key];
    const t = ctx.types?.[key];
    if (isDateType(t)) v = dateLabel(v, t);
  } else if (ctx.employee?.name && key === 'employee.name') v = ctx.employee.name;
  else if (ctx.employee?.name && key === 'employee.first_name') v = String(ctx.employee.name).trim().split(/\s+/)[0];
  else if (ctx.employee?.code && key === 'employee.code') v = ctx.employee.code;
  else if (ctx.company?.name && key === 'company.name') v = ctx.company.name;
  const text = v === null || v === undefined ? '' : String(v).replace(/\s+/g, ' ').trim();
  if (text) return { text: text.length > 60 ? `${text.slice(0, 59)}…` : text, title, known: true, state: 'filled' };
  const missing = ctx.missing ? new Set(ctx.missing) : new Set();
  let state = 'auto';
  if (missing.has(key)) state = 'missing';
  else if (input) state = input.required === false ? 'optional' : 'missing';
  return { text: short, title, known: false, state };
}

const CHIP_OPEN = /<span\b[^>]*\bdata-token="([^"]*)"[^>]*>/gi;
const SPAN_TAG = /<(\/?)span\b[^>]*>/gi;

/** Every chip back to its plain {{key}} token (a chip's label, and anything the browser put inside it, is dropped). */
export function chipsToTokens(html) {
  let out = '';
  let last = 0;
  CHIP_OPEN.lastIndex = 0;
  let m;
  while ((m = CHIP_OPEN.exec(html ?? ''))) {
    out += html.slice(last, m.index);
    // The chip ends at its own </span>, counting any spans inside it.
    SPAN_TAG.lastIndex = m.index + m[0].length;
    let depth = 1;
    let end = html.length;
    let t;
    while ((t = SPAN_TAG.exec(html))) {
      depth += t[1] ? -1 : 1;
      if (!depth) {
        end = t.index + t[0].length;
        break;
      }
    }
    const key = m[1].trim();
    out += /^[a-z0-9_.]+$/.test(key) ? `{{${key}}}` : '';
    last = end;
    CHIP_OPEN.lastIndex = end;
  }
  return out + (html ?? '').slice(last);
}

/** Split HTML into text and tags: even indexes are text, odd ones tags. */
const pieces = (html) => (html ?? '').split(/(<[^>]*>)/);

/** Plain tokens in the text (never in tags) as chips; existing chips are kept. `labelOf(key)` names each. */
export function tokensToChips(html, labelOf = (k) => k) {
  return pieces(chipsToTokens(html))
    .map((p, i) => (i % 2 ? p : p.replace(TOKEN_RE, (_, key) => chipHtml(key, labelOf(key)))))
    .join('');
}

/** The keys of every token in the HTML (chips and plain), in order, once each. */
export function tokenKeys(html) {
  return [...new Set([...chipsToTokens(html).matchAll(TOKEN_RE)].map((m) => m[1]))];
}

const VOID = /^(br|hr|img|input|meta|link|col|wbr)$/i;
const PARA = /^(p|div|h[1-6]|blockquote|pre)$/i;
const BLOCK = /^(p|div|h[1-6]|blockquote|pre|li|td|th|body)$/i;
const SPLIT = ' data-split="1"';

const tagName = (tag) => /^<\s*(\/)?\s*([a-zA-Z][a-zA-Z0-9]*)/.exec(tag);
const alignOf = (tag) => {
  const m = /text-align\s*:\s*(left|center|right|justify)/i.exec(tag ?? '');
  return m ? ` style="text-align:${m[1].toLowerCase()}"` : '';
};
const isEmpty = (html) => !/<(img|hr)\b/i.test(html) && !html.replace(/<[^>]*>/g, '').replace(/&nbsp;|\s/g, '');

/**
 * Each place to sign alone in its own paragraph, as the server expects: the paragraph around it is split (keeping its
 * alignment), inline formatting closed and reopened around it, and paragraphs left empty by the split dropped.
 * Takes token HTML (after chipsToTokens).
 */
export function isolatePlaces(html) {
  const out = [];
  const stack = []; // {name, tag, at (its index in out), split}
  const parts = pieces(html);
  parts.forEach((p, i) => {
    if (i % 2) {
      const m = tagName(p);
      if (!m || p.startsWith('<!')) {
        out.push(p);
        return;
      }
      const name = m[2].toLowerCase();
      if (m[1]) {
        const j = stack.map((s) => s.name).lastIndexOf(name);
        if (j < 0) {
          out.push(p);
          return;
        }
        const el = stack[j];
        stack.length = j;
        // A paragraph made by splitting that ended up empty is dropped.
        if (el.split && isEmpty(out.slice(el.at + 1).join(''))) out.length = el.at;
        else out.push(p);
        return;
      }
      out.push(p);
      if (!VOID.test(name) && !p.endsWith('/>')) stack.push({ name, tag: p, at: out.length - 1, split: false });
      return;
    }
    const bits = p.split(/(\{\{\s*[a-z0-9_.]+\s*\}\})/);
    bits.forEach((b, k) => {
      const key = k % 2 ? b.replace(/[{}\s]/g, '') : null;
      if (!key || !isPlace(key)) {
        if (b) out.push(b);
        return;
      }
      let bi = stack.length - 1;
      while (bi >= 0 && !BLOCK.test(stack[bi].name)) bi -= 1;
      const block = bi >= 0 ? stack[bi] : null;
      const inline = stack.slice(bi + 1);
      const place = `<p${alignOf(block?.tag)}>{{${key}}}</p>`;
      const closers = [...inline].reverse().map((s) => `</${s.name}>`);
      if (block && PARA.test(block.name)) {
        // Close the paragraph (or drop it when nothing came before the place), add the place, reopen the rest.
        if (isEmpty(out.slice(block.at + 1).join(''))) out.length = block.at;
        else out.push(...closers, `</${block.name}>`);
        out.push(place, block.tag.replace(/\s*\/?>$/, `${SPLIT}>`));
        block.at = out.length - 1;
        block.split = true;
      } else {
        out.push(...closers, place);
      }
      for (const s of inline) {
        out.push(s.tag);
        s.at = out.length - 1;
      }
    });
  });
  return out.join('').split(SPLIT).join('');
}

/** A blank's key from its label: "Monthly salary" → monthly_salary, kept unique among `taken`. */
export function inputKey(label, taken = []) {
  const base =
    String(label ?? '')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '_')
      .replace(/^_+|_+$/g, '')
      .slice(0, 36) || 'blank';
  const used = new Set(taken);
  if (!used.has(base)) return base;
  for (let n = 2; ; n += 1) if (!used.has(`${base}_${n}`)) return `${base}_${n}`;
}

const DATA_IMAGE = /^data:image\/(png|jpeg|gif);base64,/;
const HEX = /^#[0-9a-fA-F]{6}$/;
/** The most the server takes for the body, pictures included. */
export const BODY_MAX = 3_000_000;

/** The request body for preview and compose (the server refuses keys it does not know). */
export function composeBody(doc) {
  const inputs = (doc.inputs ?? [])
    .filter((i) => i.key && (i.label ?? '').trim())
    .map((i) => {
      const o = { key: i.key, label: i.label.trim().slice(0, 80), type: i.type || 'short_text', required: i.required !== false };
      if ((i.default ?? '').toString().trim()) o.default = String(i.default).slice(0, 400);
      return o;
    });
  // The blanks' values (bare keys), and details HR fills for this document only (full keys: department,
  // employee.permanent_address …) where Empora has no value.
  const values = {};
  const own = new Set(inputs.map((i) => i.key));
  for (const [k, v] of Object.entries(doc.values ?? {})) {
    if (v === undefined || v === null || !/^[a-z0-9_.]{1,80}$/.test(k)) continue;
    const text = String(v).slice(0, 2000);
    if (own.has(k) || text.trim()) values[k] = text;
  }
  const lh = doc.letterhead ?? {};
  const body = {
    title: (doc.title ?? '').trim().slice(0, 200) || 'Untitled document',
    body: isolatePlaces(chipsToTokens(doc.body ?? '')),
    pageSize: doc.pageSize || 'A4',
    inputs,
    values,
    letterhead: {
      show: lh.show !== false,
      // Only a PNG, JPEG or GIF goes into the PDF; '' (not null) means "no logo" rather than "the company's".
      logo: DATA_IMAGE.test(lh.logo ?? '') ? lh.logo : '',
      name: (lh.name ?? '').trim() || null,
      lines: (lh.lines ?? []).map((l) => (l ?? '').trim()).filter(Boolean).slice(0, 4),
      accent: HEX.test(lh.accent ?? '') ? lh.accent : null,
    },
  };
  if (doc.sampleId) body.sampleId = doc.sampleId;
  if (doc.employeeId && doc.recipient !== 'external') body.employeeId = doc.employeeId;
  return body;
}

/** Field kinds for each kind of place (the same names the field editor uses). */
const PLACE_FIELD = { signature: 'signature', initials: 'initials', name: 'name', date: 'date' };
const clamp = (n, lo = 0, hi = 1) => Math.min(Math.max(Number(n) || 0, lo), hi);

/**
 * The compose result's places as signers' fields: {company: [box], recipient: [box]}. Positions are fractions of the
 * page from its top left, as placements are; each box is marked `composed: who` so composing again replaces it.
 */
export function placementsFromPlaces(places) {
  const out = { company: [], recipient: [] };
  for (const p of places ?? []) {
    const kind = PLACE_FIELD[p.kind];
    if (!kind || !out[p.who]) continue;
    const w = clamp(p.w, 0.01);
    const h = clamp(p.h, 0.005);
    out[p.who].push({ page: p.page, kind, x: clamp(p.x, 0, 1 - w), y: clamp(p.y, 0, 1 - h), w, h, composed: p.who });
  }
  return out;
}

/**
 * Signers with the composed fields given to the people chosen for them. `placed`: {company, recipient} boxes;
 * `who`: {company: {employeeId, name} | null, recipient: …}. Earlier composed boxes are removed first; a signer that
 * was added only for them and has nothing left is removed too. Someone already signing gets the boxes added.
 */
export function assignComposed(signers, placed, who) {
  let out = signers.map((s) => ({ ...s, placements: s.placements.filter((b) => !b.composed) }));
  const wanted = new Set(['company', 'recipient'].map((r) => who?.[r]?.employeeId).filter(Boolean));
  out = out.filter((s) => !s.addedFor || s.placements.length || wanted.has(s.employeeId));
  for (const role of ['company', 'recipient']) {
    const boxes = placed?.[role] ?? [];
    const person = who?.[role];
    if (!boxes.length || !person?.employeeId) continue;
    const i = out.findIndex((s) => s.employeeId === person.employeeId);
    if (i >= 0) out[i] = { ...out[i], placements: [...out[i].placements, ...boxes] };
    else out.push({ employeeId: person.employeeId, name: person.name ?? 'Employee', placements: boxes, addedFor: role });
  }
  return out;
}

/**
 * The preview's X-Missing-Details header ([{key, label}]) as a list, each with the key its value goes under in
 * `values`: a blank's bare key (input.salary → salary), any other detail its full key.
 */
export function missingDetails(header) {
  try {
    const list = JSON.parse(header || '[]');
    return Array.isArray(list)
      ? list
          .filter((m) => m && typeof m.key === 'string')
          .map((m) => ({ key: m.key, label: m.label || m.key, valueKey: m.key.startsWith('input.') ? m.key.slice(6) : m.key }))
      : [];
  } catch {
    return [];
  }
}

/** Where the unsaved document is kept in the browser, per person. */
export const draftKey = (userId) => `empora.esign.compose.${userId ?? 'me'}`;
/** A logo bigger than this is not kept in the browser (the company's own comes back on restore). */
export const DRAFT_LOGO_MAX = 200_000;

const store = (s) => {
  try {
    return s ?? globalThis.localStorage ?? null;
  } catch {
    return null;
  }
};

/** Keep the unsaved document (never throws: storage may be full, blocked or missing). */
export function saveDraft(key, doc, storage) {
  try {
    const lh = doc.letterhead ?? {};
    const big = (lh.logo ?? '').length > DRAFT_LOGO_MAX;
    const keep = {
      title: doc.title,
      body: doc.body,
      sampleId: doc.sampleId ?? null,
      recipient: doc.recipient ?? null,
      inputs: doc.inputs ?? [],
      values: doc.values ?? {},
      pageSize: doc.pageSize,
      employeeId: doc.employeeId ?? null,
      employeeName: doc.employeeName ?? null,
      employeeCode: doc.employeeCode ?? null,
      letterhead: big ? { ...lh, logo: undefined, logoDropped: true } : lh,
      savedAt: Date.now(),
    };
    store(storage)?.setItem(key, JSON.stringify(keep));
    return true;
  } catch {
    return false;
  }
}

/** The unsaved document, or null. */
export function loadDraft(key, storage) {
  try {
    const raw = store(storage)?.getItem(key);
    const d = raw ? JSON.parse(raw) : null;
    return d && typeof d === 'object' && typeof d.body === 'string' ? d : null;
  } catch {
    return null;
  }
}

export function clearDraft(key, storage) {
  try {
    store(storage)?.removeItem(key);
  } catch {
    /* nothing kept */
  }
}

const filled = (v) => v !== undefined && v !== null && String(v).trim() !== '';

/**
 * The details still to fill in: the document's required blanks still empty, and the details the preview said the
 * records have no value for (`missing`, from missingDetails) that nobody typed yet. Each {key (the token's key),
 * valueKey (where its value goes in `values`), label}.
 */
export function toFill(doc, missing = []) {
  const vals = doc?.values ?? {};
  const out = [];
  for (const i of doc?.inputs ?? [])
    if (i.required !== false && !filled(vals[i.key] ?? i.default)) out.push({ key: `input.${i.key}`, valueKey: i.key, label: i.label || i.key });
  const own = new Set((doc?.inputs ?? []).map((i) => i.key));
  for (const m of missing)
    if (!own.has(m.valueKey) && !filled(vals[m.valueKey]) && !out.some((o) => o.valueKey === m.valueKey))
      out.push({ key: m.key, valueKey: m.valueKey, label: m.label || m.key });
  return out;
}

/** How many details are still to fill in (toFill). */
export const countToFill = (doc, missing = []) => toFill(doc, missing).length;

/** What a chip is replaced with in the text: a picture (a data: URL from images.js) or typed text. */
export function pictureHtml(src, width) {
  if (!/^data:image\/(png|jpeg|gif);base64,[A-Za-z0-9+/=]+$/.test(src ?? '')) return '';
  const w = Math.max(16, Math.min(Math.round(Number(width) || 200), 600));
  return `<img src="${src}" alt="" style="width:${w}px">`;
}
export const textHtml = (text) => esc(String(text ?? '').replace(/\s+/g, ' ').trim());

/** Blank types: what HR picks in "Add field". Both date types hold an AD ISO date; the server prints 'date' in AD and
 * 'bs_date' in Bikram Sambat. */
export const INPUT_TYPES = [
  { value: 'short_text', label: 'Text' },
  { value: 'long_text', label: 'Long text' },
  { value: 'number', label: 'Number' },
  { value: 'date', label: 'Date (AD)' },
  { value: 'bs_date', label: 'Date (BS)' },
];
export const isDateType = (t) => t === 'date' || t === 'bs_date';

const AD_MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

/** An AD ISO date as the PDF prints it: "1 December 2026" (AD) or "16 Mangsir 2083" (BS). Anything else as it is. */
export function dateLabel(iso, type = 'date') {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso ?? ''));
  if (!m) return String(iso ?? '');
  if (type === 'bs_date') {
    try {
      const b = adToBs(String(iso));
      return `${b.day} ${BS_MONTH_NAMES_EN[b.month - 1]} ${b.year}`;
    } catch {
      return String(iso);
    }
  }
  return `${Number(m[3])} ${AD_MONTHS[Number(m[2]) - 1] ?? m[2]} ${m[1]}`;
}

/** A date blank switched between AD and BS: only its type changes, the value (an AD ISO date) stays. */
export function switchDateType(doc, key) {
  return {
    ...doc,
    inputs: (doc.inputs ?? []).map((i) => (i.key === key && isDateType(i.type) ? { ...i, type: i.type === 'date' ? 'bs_date' : 'date' } : i)),
  };
}

/** A new blank of `type` named `label` added to the document: [doc, its token key]. The key comes from the label. */
export function addInput(doc, label, type = 'short_text') {
  const name = String(label ?? '').trim().slice(0, 80) || 'Blank';
  const key = inputKey(name, (doc.inputs ?? []).map((i) => i.key));
  const t = INPUT_TYPES.some((x) => x.value === type) ? type : 'short_text';
  return [{ ...doc, inputs: [...(doc.inputs ?? []), { key, label: name, type: t, required: true, custom: true }] }, `input.${key}`];
}

/** Details that come from the employee's record (not today's date or the fiscal year, which are in "Dates" too). */
const NOT_FROM_EMPLOYEE = new Set(['today', 'today_ad', 'fiscal_year', 'last_fiscal_year']);
const EMPLOYEE_GROUPS = new Set(['employee', 'job', 'dates', 'pay']);
const EMPLOYEE_KEY = /^(employee|salary|manager|service)[._]|^(designation|department|branch|grade|employment_type|join_date|exit_date|probation_end)/;

/**
 * Is `key` filled in from the chosen employee? `groupOf`: {key: setup group} (placeholders from GET /compose/setup);
 * without it the key's name decides.
 */
export function isEmployeeDetail(key, groupOf = {}) {
  if (!key || NOT_FROM_EMPLOYEE.has(key) || isPlace(key) || key.startsWith('input.') || key.startsWith('company.')) return false;
  if (groupOf[key]) return EMPLOYEE_GROUPS.has(groupOf[key]);
  return EMPLOYEE_KEY.test(key);
}

/** Initials for an avatar: "Sita Kumari Sharma" → "SS". */
export function initials(name) {
  const w = String(name ?? '').trim().split(/\s+/).filter(Boolean);
  if (!w.length) return '?';
  return ((w[0][0] ?? '') + (w.length > 1 ? w[w.length - 1][0] : '')).toUpperCase();
}

/**
 * The control a value is typed with: a blank's own type, or for a detail from the records its placeholder type from
 * setup ('bs_date' and 'date' pick an AD ISO date, shown in BS or AD); anything else is a line of text ('detail').
 * `types`: {key: placeholder type}; `inputs`: the document's blanks.
 */
export function fieldType(key, { inputs = [], types = {} } = {}) {
  if (key?.startsWith('input.')) {
    const t = inputs.find((i) => i.key === key.slice(6))?.type;
    return INPUT_TYPES.some((x) => x.value === t) ? t : 'short_text';
  }
  return isDateType(types[key]) ? types[key] : 'detail';
}
