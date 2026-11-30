import { adToBs, bsToAd, daysInBsMonth, supportedBsYears, weekdayOf } from '@/lib/bs-calendar';

/**
 * Cells for a BS month grid, padded to full weeks starting Sunday (Nepal's week starts Sunday). Each cell's `weeklyOff`
 * marks the weekdays in `weeklyOffDays` (0 = Sunday … 6 = Saturday), by default Saturday, Nepal's public weekly
 * holiday. Pages that show a person's or a team's days pass the real ones (GET /shifts/calendar gives them, and its
 * per-day `weeklyOff` also follows the roster); `saturday` stays for the date picker.
 */
export function bsMonthGrid(year, month, weeklyOffDays = [6]) {
  const cell = (ad, bs, inMonth) => {
    const weekday = weekdayOf(ad);
    return { ad, bs, weekday, saturday: weekday === 6, weeklyOff: weeklyOffDays.includes(weekday), inMonth };
  };
  const days = daysInBsMonth(year, month);
  const cells = [];
  const firstAd = bsToAd({ year, month, day: 1 });
  const lead = weekdayOf(firstAd);
  for (let i = lead; i > 0; i--) {
    const ad = shiftAd(firstAd, -i);
    const bs = safe(ad);
    if (bs) cells.push(cell(ad, bs, false));
  }
  for (let day = 1; day <= days; day++) {
    const ad = bsToAd({ year, month, day });
    cells.push(cell(ad, { year, month, day }, true));
  }
  while (cells.length % 7 !== 0) {
    const last = cells[cells.length - 1];
    const ad = shiftAd(last.ad, 1);
    const bs = safe(ad);
    if (!bs) break;
    cells.push(cell(ad, bs, false));
  }
  return cells;
}

/**
 * Cells for a Gregorian (AD) month, padded to full weeks starting Sunday, in the same shape as bsMonthGrid so one date
 * picker draws either calendar. `bs` is null for a day outside the BS calendar table.
 */
export function adMonthGrid(year, month, weeklyOffDays = [6]) {
  const iso = (y, m, d) => `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
  const cell = (ad, inMonth) => {
    const weekday = weekdayOf(ad);
    return { ad, bs: safe(ad), weekday, saturday: weekday === 6, weeklyOff: weeklyOffDays.includes(weekday), inMonth };
  };
  const firstAd = iso(year, month, 1);
  const days = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const cells = [];
  for (let i = weekdayOf(firstAd); i > 0; i--) cells.push(cell(shiftAd(firstAd, -i), false));
  for (let day = 1; day <= days; day++) cells.push(cell(iso(year, month, day), true));
  while (cells.length % 7 !== 0) cells.push(cell(shiftAd(cells[cells.length - 1].ad, 1), false));
  return cells;
}

/** The previous or next Gregorian month (no clamping: any AD year can be drawn). */
export function adPrevMonth(y, m) {
  return m === 1 ? { year: y - 1, month: 12 } : { year: y, month: m - 1 };
}
export function adNextMonth(y, m) {
  return m === 12 ? { year: y + 1, month: 1 } : { year: y, month: m + 1 };
}

export function shiftAd(ad, days) {
  return new Date(new Date(`${ad}T00:00:00Z`).getTime() + days * 86_400_000).toISOString().slice(0, 10);
}

export function safe(ad) {
  try {
    return adToBs(ad);
  } catch {
    return null;
  }
}

/** Previous month, clamped to the supported calendar (the first supported month stays put). */
export function prevMonth(y, m) {
  const next = m === 1 ? { year: y - 1, month: 12 } : { year: y, month: m - 1 };
  return inRange(next.year) ? next : { year: y, month: m };
}
/** Next month, clamped to the supported calendar. */
export function nextMonth(y, m) {
  const next = m === 12 ? { year: y + 1, month: 1 } : { year: y, month: m + 1 };
  return inRange(next.year) ? next : { year: y, month: m };
}

export function inRange(y) {
  const r = supportedBsYears();
  return y >= r.min && y <= r.max;
}

/** Parse typed input in either calendar; returns AD ISO or null. */
export function parseTyped(text, calendar) {
  const m = /^\s*(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\s*$/.exec(text);
  if (!m) return null;
  const y = Number(m[1]);
  const mo = Number(m[2]);
  const d = Number(m[3]);
  try {
    if (calendar === 'bs') return bsToAd({ year: y, month: mo, day: d });
    const iso = `${y}-${String(mo).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
    if (new Date(`${iso}T00:00:00Z`).toISOString().slice(0, 10) !== iso) return null;
    return iso;
  } catch {
    return null;
  }
}

/**
 * A typed date in either calendar (docs/rigo-parity CH-24): "2026-10-14 AD" or "2083-06-28 BS" say which; otherwise it
 * is read in the calendar shown, and in the other when it is not a date there. Returns { iso, calendar } or null.
 */
export function parseTypedAny(text, shownCalendar) {
  const m = /^\s*(.*?)\s*\b(ad|bs)\.?\s*$/i.exec(String(text ?? ''));
  if (m) {
    const cal = m[2].toLowerCase();
    const iso = parseTyped(m[1], cal);
    return iso ? { iso, calendar: cal } : null;
  }
  const other = shownCalendar === 'ad' ? 'bs' : 'ad';
  for (const cal of [shownCalendar, other]) {
    const iso = parseTyped(text, cal);
    if (iso) return { iso, calendar: cal };
  }
  return null;
}

/** Holidays by AD date from GET /shifts/calendar days: `label` names them ("(optional)" after an optional one) and
 *  `off` is true only when one of them is a day off for everyone it applies to. An optional holiday is a working day
 *  unless the person takes it, so it must not look like a day off. */
export function holidayMap(days) {
  const out = new Map();
  for (const d of days ?? []) {
    if (!d.holidays?.length) continue;
    out.set(d.date, {
      label: d.holidays.map((h) => (h.optional ? `${h.name_en} (optional)` : h.name_en)).join(', '),
      off: d.holidays.some((h) => !h.optional),
    });
  }
  return out;
}
