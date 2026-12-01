import {
  IconAt,
  IconCalendar,
  IconCheckbox,
  IconHash,
  IconLetterCase,
  IconPhoto,
  IconSelector,
  IconSignature,
  IconTypography,
  IconUser,
} from '@tabler/icons-react';
import { BS_MONTH_NAMES_EN, bsToAd } from '@/lib/bs-calendar';
import { safeAdToBs } from '../../lib/format';
import './esign.css';

/**
 * The field types HR can place, in palette order within their group. w/h are the default size as fractions of the
 * page. auto: filled in for the signer (they can still change it). image: drawn or typed by the signer, not text.
 * choices: a list of options (dropdown). labelled: HR names it.
 */
export const FIELD_TYPES = {
  signature: { label: 'Signature', icon: IconSignature, w: 0.26, h: 0.065, image: true, group: 'sign', hint: 'Their signature' },
  initials: { label: 'Initials', icon: IconLetterCase, w: 0.09, h: 0.045, image: true, group: 'sign', hint: 'Their initials' },
  date: { label: 'Date', icon: IconCalendar, w: 0.15, h: 0.028, auto: true, group: 'sign', hint: 'The day they sign, in AD or BS' },
  name: { label: 'Name', icon: IconUser, w: 0.24, h: 0.028, auto: true, group: 'about', hint: 'Filled in with their name' },
  email: { label: 'Email', icon: IconAt, w: 0.26, h: 0.028, auto: true, group: 'about', hint: 'Filled in with their email' },
  text: { label: 'Text', icon: IconTypography, w: 0.24, h: 0.028, labelled: true, group: 'fill', hint: 'Something they type' },
  number: { label: 'Number', icon: IconHash, w: 0.14, h: 0.028, labelled: true, group: 'fill', hint: 'A number they type' },
  checkbox: { label: 'Checkbox', icon: IconCheckbox, w: 0.028, h: 0.02, labelled: true, group: 'fill', hint: 'A box they tick' },
  select: { label: 'Dropdown', icon: IconSelector, w: 0.2, h: 0.028, labelled: true, choices: true, group: 'fill', hint: 'One choice from a list' },
  image: { label: 'Picture', icon: IconPhoto, w: 0.16, h: 0.07, mine: true, group: 'other', hint: 'A picture you add, such as a logo or stamp' },
};

/** The palette's sections, in order. */
export const FIELD_GROUPS = [
  { key: 'sign', label: 'Signing' },
  { key: 'about', label: 'About them' },
  { key: 'fill', label: 'They fill in' },
  { key: 'other', label: 'Other' },
];

/** Field types each kind of person can be given: HR's own ("Me") are filled before sending. */
export const TYPES_FOR = {
  me: ['text', 'date', 'name', 'checkbox', 'image'],
  person: ['signature', 'initials', 'date', 'name', 'email', 'text', 'number', 'checkbox', 'select'],
};

export const kindOf = (b) => b.kind ?? 'signature';

/** A date field's calendar: 'bs' (Bikram Sambat) or 'ad' (Gregorian, also when not set). */
export const dateCalendar = (b) => (b?.calendar === 'bs' ? 'bs' : 'ad');

/** What a box is called in lists and on the page: its label, or the type's name ("Date (BS)" for a date). */
export const fieldName = (b) => {
  const k = kindOf(b);
  if (k === 'date') return `Date (${dateCalendar(b).toUpperCase()})`;
  return FIELD_TYPES[k]?.labelled && b.label ? b.label : FIELD_TYPES[k]?.label ?? 'Field';
};

const AD_MONTH_NAMES = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];

/**
 * An ISO (AD) date as a date field prints it in its calendar: "1 December 2026" (AD) or "15 Mangsir 2083" (BS). A
 * day outside the BS calendar table falls back to the AD form. Empty for no date.
 */
export function dateLabel(ad, calendar) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(ad ?? '');
  if (!m) return '';
  const iso = m[0];
  if (calendar === 'bs') {
    const bs = safeAdToBs(iso);
    if (bs) return `${bs.day} ${BS_MONTH_NAMES_EN[bs.month - 1]} ${bs.year}`;
  }
  return `${Number(m[3])} ${AD_MONTH_NAMES[Number(m[2]) - 1]} ${m[1]}`;
}

/** The ISO (AD) date a dateLabel names in `calendar` ("15 Mangsir 2083" with 'bs'), or null when it names none. */
export function parseDateLabel(text, calendar) {
  const m = /^\s*(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})\s*$/.exec(text ?? '');
  if (!m) return null;
  const day = Number(m[1]);
  const year = Number(m[3]);
  const names = calendar === 'bs' ? BS_MONTH_NAMES_EN : AD_MONTH_NAMES;
  const month = names.findIndex((n) => n.toLowerCase() === m[2].toLowerCase()) + 1;
  if (!month) return null;
  try {
    const iso =
      calendar === 'bs' ? bsToAd({ year, month, day }) : `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
    if (calendar !== 'bs' && new Date(`${iso}T00:00:00Z`).toISOString().slice(0, 10) !== iso) return null;
    return dateLabel(iso, calendar) === `${day} ${names[month - 1]} ${year}` ? iso : null;
  } catch {
    return null;
  }
}

/** Name, email and date are always required; signature and initials too; the rest when HR says so. */
export const isRequired = (b) => {
  if (b.value !== undefined) return false; // HR's own fields are filled before sending
  const k = kindOf(b);
  return FIELD_TYPES[k]?.auto || FIELD_TYPES[k]?.image ? true : b.required !== false;
};

/** A new box of `kind` centred on (fx, fy), kept on the page. */
export function newBox(kind, page, fx, fy) {
  const { w, h } = FIELD_TYPES[kind];
  const box = {
    page,
    kind,
    x: Math.min(Math.max(fx - w / 2, 0), 1 - w),
    y: Math.min(Math.max(fy - h / 2, 0), 1 - h),
    w,
    h,
  };
  if (FIELD_TYPES[kind].labelled) Object.assign(box, { label: '', required: true });
  if (FIELD_TYPES[kind].choices) box.options = ['Yes', 'No'];
  if (kind === 'date') box.calendar = 'ad';
  return box;
}

/** What the server accepts for a box (drops editor-only keys). */
export function cleanBox(b) {
  const out = { page: b.page, kind: kindOf(b), x: b.x, y: b.y, w: b.w, h: b.h };
  if (FIELD_TYPES[out.kind].labelled) {
    out.label = (b.label ?? '').trim() || null;
    out.required = b.required !== false;
  }
  if (FIELD_TYPES[out.kind].choices) out.options = (b.options ?? []).map((o) => o.trim()).filter(Boolean);
  if (out.kind === 'date') out.calendar = dateCalendar(b);
  return out;
}

/**
 * For full-screen dialogs that fit the window: used instead of the theme's scrolling wrapper, so the header, steps
 * and footer stay put and only the dialog's own panels scroll.
 */
export function FitWindow({ children }) {
  return <div className="hj-sw-fit">{children}</div>;
}
