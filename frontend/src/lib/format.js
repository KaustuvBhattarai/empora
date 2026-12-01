import { adToBs, formatBs, BS_MONTH_NAMES_EN } from '@/lib/bs-calendar';

export const NPT_OFFSET_MIN = 345;

/** Group with lakh/crore (12,34,567) or international (1,234,567) separators. */
export function groupDigits(intPart, style = 'lakh') {
  if (style === 'intl') return intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  if (intPart.length <= 3) return intPart;
  const last3 = intPart.slice(-3);
  const rest = intPart.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',');
  return `${rest},${last3}`;
}

/** Money from a decimal string or number; never floats internally beyond display. */
export function fmtMoney(value, opts = {}) {
  if (value === null || value === undefined || value === '') return '—';
  const decimals = opts.decimals ?? 2;
  const n = typeof value === 'number' ? value.toFixed(decimals) : Number(value).toFixed(decimals);
  const neg = n.startsWith('-');
  const [i, f] = n.replace('-', '').split('.');
  let s = groupDigits(i ?? '0', opts.style ?? 'lakh') + (decimals > 0 ? `.${f ?? ''}` : '');
  const cur = opts.currency === false ? '' : 'NPR ';
  return `${neg ? '−' : ''}${cur}${s}`;
}

export function fmtNum(value, _numerals = 'latin') {
  return typeof value === 'number' ? value.toLocaleString('en-US') : String(value);
}

/** 503 → "8 h 23 m"; 0 → "0 m". */
export function minutesToHm(min, numerals = 'latin') {
  if (min === null || min === undefined) return '—';
  const h = Math.floor(min / 60);
  const m = min % 60;
  const s = h > 0 ? (m > 0 ? `${h} h ${m} m` : `${h} h`) : `${m} m`;
  return fmtNum(s, numerals);
}

/** HH:MM in Nepal time for an ISO instant or Date. */
export function fmtTime(iso, numerals = 'latin') {
  if (!iso) return '—';
  const ms = typeof iso === 'string' ? Date.parse(iso) : iso.getTime();
  if (Number.isNaN(ms)) return '—';
  return fmtNum(new Date(ms + NPT_OFFSET_MIN * 60_000).toISOString().slice(11, 16), numerals);
}

export function todayNpt() {
  return new Date(Date.now() + NPT_OFFSET_MIN * 60_000).toISOString().slice(0, 10);
}

/**
 * Nepal's wall clock at an instant (an ISO string, Date or epoch ms) as "yyyy-mm-ddThh:mm:ss.sssZ" read as Nepal time,
 * or null for no date. Every Nepal date and time shown is cut from this, never from the device's time zone (UX-018):
 * Nepal has no daylight saving, so the offset is fixed.
 */
export function nptIso(instant) {
  if (instant === null || instant === undefined || instant === '') return null;
  const ms = typeof instant === 'number' ? instant : typeof instant === 'string' ? Date.parse(instant) : instant.getTime();
  return Number.isNaN(ms) ? null : new Date(ms + NPT_OFFSET_MIN * 60_000).toISOString();
}

/** The Nepal calendar date (yyyy-mm-dd, AD) of an instant, or null. */
export function nptDateOf(instant) {
  return nptIso(instant)?.slice(0, 10) ?? null;
}

/** A Nepal date and HH:MM (or HH:MM:SS) as an ISO instant with Nepal's +05:45 offset, for sending to the server. */
export function nptInstant(date, time) {
  return `${date}T${time.length === 5 ? `${time}:00` : time}+05:45`;
}

/** The Nepal date and HH:MM of an instant, for editing: `{ date, time }`, or null. */
export function splitNpt(instant) {
  const s = nptIso(instant);
  return s ? { date: s.slice(0, 10), time: s.slice(11, 16) } : null;
}

export function addDays(ad, days) {
  return new Date(new Date(`${ad}T00:00:00Z`).getTime() + days * 86_400_000).toISOString().slice(0, 10);
}

const AD_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** Gregorian "14 Oct 2026", for the small secondary date shown next to a Bikram Sambat date. */
export function fmtGregorian(ad) {
  if (!ad) return '—';
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(ad);
  if (!m) return ad;
  return `${Number(m[3])} ${AD_MONTHS[Number(m[2]) - 1]} ${m[1]}`;
}

let dateDisplay = 'bs';

/** How dates read for this person (AD-26): 'bs', 'ad' or 'both'. Set by the appearance provider from their choice. */
export function setDateDisplay(mode) {
  dateDisplay = ['bs', 'ad', 'both'].includes(mode) ? mode : 'bs';
}

/**
 * The app's date format: Bikram Sambat, e.g. "28 Ashwin 2083". Input is the ISO (AD) date the API uses.
 * Dates outside the calendar table fall back to the Gregorian form. A person who chose English dates sees
 * "14 Oct 2026"; one who chose both sees "28 Ashwin 2083 (14 Oct 2026)".
 */
export function fmtAd(ad) {
  if (!ad) return '—';
  const iso = ad.slice(0, 10);
  if (dateDisplay === 'ad') return fmtGregorian(iso);
  const bs = safeAdToBs(iso);
  if (!bs) return fmtGregorian(iso);
  const long = `${bs.day} ${BS_MONTH_NAMES_EN[bs.month - 1]} ${bs.year}`;
  return dateDisplay === 'both' ? `${long} (${fmtGregorian(iso)})` : long;
}

/** Same as fmtAd; reads better at call sites. */
export const fmtDate = fmtAd;

export function safeAdToBs(ad) {
  try {
    return adToBs(ad);
  } catch {
    return null;
  }
}

/** Primary BS, muted AD: { bs: '2083-05-12', bsLong: '12 Bhadra 2083', ad: '28 Aug 2026' } */
export function dualDate(ad, lang = 'en', numerals = 'latin') {
  if (!ad) return { bs: '—', bsLong: '—', ad: '—' };
  const iso = ad.slice(0, 10);
  const bs = safeAdToBs(iso);
  if (!bs) return { bs: iso, bsLong: iso, ad: fmtGregorian(iso) };
  void lang;
  void numerals;
  const month = BS_MONTH_NAMES_EN[bs.month - 1];
  return { bs: formatBs(bs), bsLong: `${bs.day} ${month} ${bs.year}`, ad: fmtGregorian(iso) };
}

export function bsMonthLabel(bsYear, bsMonth, lang = 'en', numerals = 'latin') {
  void lang;
  void numerals;
  return `${BS_MONTH_NAMES_EN[bsMonth - 1]} ${bsYear}`;
}

/** Fiscal year label from an AD date: "2083/84". */
export function fiscalLabel(ad) {
  const bs = safeAdToBs(ad);
  if (!bs) return '';
  const start = bs.month >= 4 ? bs.year : bs.year - 1;
  return `${start}/${String(start + 1).slice(-2)}`;
}

export function pct(n) {
  return n === null || n === undefined ? '—' : `${Math.round(n)}%`;
}

export function relativeTime(iso) {
  if (!iso) return '—';
  const ms = typeof iso === 'string' ? Date.parse(iso) : iso.getTime();
  const diff = Date.now() - ms;
  const min = Math.round(diff / 60_000);
  if (min < 1) return 'just now';
  if (min < 60) return `${min} min ago`;
  const h = Math.round(min / 60);
  if (h < 48) return `${h} h ago`;
  return `${Math.round(h / 24)} d ago`;
}

export function truncate(s, n = 40) {
  if (!s) return '';
  return s.length > n ? `${s.slice(0, n - 1)}…` : s;
}

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

/** "Tue, 27 Ashwin 2083" */
export function fmtDateLong(ad) {
  if (!ad) return '—';
  const iso = ad.slice(0, 10);
  const d = new Date(`${iso}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return ad;
  return `${WEEKDAYS[d.getUTCDay()]}, ${fmtAd(iso)}`;
}

/** "27 Ashwin" within the current BS year, otherwise "27 Ashwin 2082". */
export function fmtDateShort(ad) {
  if (!ad) return '—';
  const iso = ad.slice(0, 10);
  const full = fmtAd(iso);
  const bs = safeAdToBs(iso);
  const now = safeAdToBs(todayNpt());
  return bs && now && bs.year === now.year ? full.replace(/ \d{4}$/, '') : full;
}

/** "Good morning" etc. in Nepal time. */
export function greeting() {
  const h = new Date(Date.now() + NPT_OFFSET_MIN * 60_000).getUTCHours();
  return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
}

/** "1 file", "3 files"; `many` defaults to `one` + "s" (audit 03 CPY-3: no "file(s)"). */
export function plural(n, one, many) {
  const count = Number(n) || 0;
  return `${count.toLocaleString('en-US')} ${count === 1 ? one : (many ?? `${one}s`)}`;
}

/** "Rita, Hari and Sita"; with `max`, "Rita, Hari and 3 others". */
export function listOf(items, max) {
  const xs = (items ?? []).filter(Boolean);
  if (max && xs.length > max) return `${xs.slice(0, max).join(', ')} and ${plural(xs.length - max, 'other')}`;
  if (xs.length <= 1) return xs[0] ?? '';
  return `${xs.slice(0, -1).join(', ')} and ${xs[xs.length - 1]}`;
}
