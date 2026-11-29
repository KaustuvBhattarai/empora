/**
 * Sentence case for labels (UX-017, the design system's rule): only the first word and proper nouns start with a
 * capital. Used for the RigoHR menu, whose wording is kept but whose Title Case ("Employee List", "Leave Requests")
 * sat beside Empora's own sentence case ("Request time off"). Acronyms (HR, CIT, KSAs) and the names below keep
 * their capitals.
 */

const PROPER = new Set([
  // places, languages, calendars, names
  'Nepal',
  'Nepali',
  'English',
  'Gregorian',
  'Bikram',
  'Sambat',
  'Empora',
  'Rigo',
  'RigoHR',
  'Hulas',
  'Vibes',
  'Dashain',
  'Tihar',
  'Sec',
  // Nepali months
  'Baishakh',
  'Jestha',
  'Ashadh',
  'Shrawan',
  'Bhadra',
  'Ashwin',
  'Kartik',
  'Mangsir',
  'Poush',
  'Magh',
  'Falgun',
  'Chaitra',
  // English months and days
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
  'Sunday',
  'Monday',
  'Tuesday',
  'Wednesday',
  'Thursday',
  'Friday',
  'Saturday',
  // products
  'ZKTeco',
  'Hikvision',
  'Excel',
  'Google',
  'Microsoft',
  'WhatsApp',
  'Viber',
]);

const ACRONYM = /^[A-Z][A-Z0-9]+s?$/; // HR, CIT, PF, KSAs, 2FA is not matched (starts with a digit) and stays as is
const TITLE_WORD = /^[A-Z][a-z]+$/; // Employee
const JOINED_WORD = /^[A-Z][a-z]+[A-Z][a-z]+$/; // PayDay

function lowerWord(part) {
  if (!part || ACRONYM.test(part) || PROPER.has(part)) return part;
  if (TITLE_WORD.test(part) || JOINED_WORD.test(part)) return part.toLowerCase();
  return part;
}

/** One word, keeping the punctuation around it: "(Legacy)" -> "(legacy)", "Pre-Payroll" -> "pre-payroll". */
function lowerToken(token) {
  const m = token.match(/^([^A-Za-z0-9]*)(.*?)([^A-Za-z0-9]*)$/);
  if (!m) return token;
  const [, lead, core, tail] = m;
  return lead + core.split('-').map(lowerWord).join('-') + tail;
}

export function sentenceCase(label) {
  if (typeof label !== 'string' || !label) return label;
  const tokens = label.split(/(\s+)/);
  let first = true;
  return tokens
    .map((t) => {
      if (!t.trim()) return t;
      if (first) {
        first = false;
        // The first word keeps its capital; a hyphenated first word lowers what follows the hyphen.
        const [head, ...rest] = t.split('-');
        return [head, ...rest.map((r) => lowerToken(r))].join('-');
      }
      return lowerToken(t);
    })
    .join('');
}
