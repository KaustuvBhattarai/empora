const HHMM = /^([01]\d|2[0-3]):([0-5]\d)$/;

const minutes = (hhmm) => {
  const m = HHMM.exec(hhmm ?? '');
  return m ? Number(m[1]) * 60 + Number(m[2]) : null;
};

const hhmm = (min) => `${String(Math.floor(min / 60)).padStart(2, '0')}:${String(min % 60).padStart(2, '0')}`;

/** 'HH:MM' halfway through a shift, rounded down to the minute (a shift whose end is not after its start runs past
 * midnight): where a half-day leave splits a shift that has no cut-off of its own. Null for times that are not HH:MM. */
export function middleOfShift(start, end) {
  const a = minutes(start);
  const b = minutes(end);
  if (a === null || b === null) return null;
  const span = b > a ? b - a : b + 1440 - a;
  return hhmm((a + Math.floor(span / 2)) % 1440);
}

/** Whether a half-day leave cut-off lies strictly inside the shift; an empty cut-off (the middle is used) is fine. */
export function cutoffInsideShift(start, end, cutoff) {
  if (!cutoff) return true;
  const a = minutes(start);
  const b = minutes(end);
  const c = minutes(cutoff);
  if (a === null || b === null || c === null) return false;
  const span = b > a ? b - a : b + 1440 - a;
  const after = (((c - a) % 1440) + 1440) % 1440;
  return after > 0 && after < span;
}

/** RigoHR's shift types. */
export const SHIFT_KINDS = [
  { value: 'regular', label: 'Regular' },
  { value: 'overnight', label: 'Overnight' },
  { value: 'flexi', label: 'Flexi' },
];

/** The shift type for the hours: Flexi stays Flexi; otherwise Overnight when the end is not after the start, else
 * Regular (the server refuses a type that contradicts the hours). Times that are not HH:MM keep the current type. */
export function kindForHours(start, end, current) {
  if (current === 'flexi') return 'flexi';
  const a = minutes(start);
  const b = minutes(end);
  if (a === null || b === null) return current ?? 'regular';
  return b <= a ? 'overnight' : 'regular';
}

/** Whether both break times are given or neither (the server refuses one without the other). */
export function breakTimesPaired(breakStart, breakEnd) {
  return !breakStart === !breakEnd;
}

/** The toast after saving a shift: when new hours were dated, from when they apply and how many days are recalculated
 * or were left because payroll locked them. `dateLabel` turns an AD date into the BS label. */
export function shiftSavedMessage(r, dateLabel) {
  if (!r?.version) return 'Shift saved.';
  const parts = [`Shift saved. The new hours apply from ${dateLabel(r.version.from)}.`];
  if (r.recalculated) parts.push(`${r.recalculated} day(s) are being recalculated.`);
  if (r.locked) parts.push(`${r.locked} day(s) locked by payroll were left as they are.`);
  return parts.join(' ');
}
