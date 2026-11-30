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
