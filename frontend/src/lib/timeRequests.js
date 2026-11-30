/**
 * Time requests as RigoHR's Time Request and Assign Time screens have them (server: empora/regularisation/services.py):
 * one line per day with a check-in and a check-out (the check-out may be on the next day), a note for each, and what
 * the device recorded that day. Pure helpers for the forms, the Time Requests list and the approval card.
 */
import { addDays, splitNpt } from './format';

export const TIME_RE = /^([01]\d|2[0-3]):[0-5]\d$/;

/** RigoHR's "Initiated By": the employee, someone filing for them through their chain, or HR's Assign Time. */
export const INITIATED_LABEL = { self: 'Self', manager: 'Manager', admin: 'Admin' };
export const initiatedLabel = (v) => INITIATED_LABEL[v] ?? '-';

let seq = 0;

/** A blank day for the form. */
export function newLine(localDate) {
  seq += 1;
  return { key: `l${seq}`, localDate, inTime: '', inNote: '', outTime: '', outNextDay: false, outNote: '' };
}

/** "+ Next day": a blank line for the day after the last one, or null when that day has not come yet. */
export function nextLine(lines, today) {
  const last = lines
    .map((l) => l.localDate)
    .filter(Boolean)
    .sort()
    .at(-1);
  if (!last) return newLine(today);
  const d = addDays(last, 1);
  return d > today ? null : newLine(d);
}

/**
 * The form's own checks, as the server's: each day once, a check-in or a check-out (HH:MM), the check-out after the
 * check-in unless it is on the next day, and a note for each time given when `needNotes`. {ok, errors: {[key]: {...}}}.
 */
export function checkLines(lines, { needNotes = true } = {}) {
  const errors = {};
  const seen = new Set();
  for (const l of lines) {
    const e = {};
    if (!l.localDate) e.localDate = 'Choose the date';
    else if (seen.has(l.localDate)) e.localDate = 'This day is already in the request';
    seen.add(l.localDate);
    const inT = (l.inTime ?? '').trim();
    const outT = (l.outTime ?? '').trim();
    if (!inT && !outT) e.inTime = 'Give a check-in or a check-out time';
    if (inT && !TIME_RE.test(inT)) e.inTime = 'Use HH:MM, for example 09:30';
    if (outT && !TIME_RE.test(outT)) e.outTime = 'Use HH:MM, for example 17:30';
    if (!e.inTime && !e.outTime && inT && outT && !l.outNextDay && outT <= inT)
      e.outTime = 'Must be after the check-in; switch on Next day for a check-out after midnight';
    if (needNotes && inT && !(l.inNote ?? '').trim()) e.inNote = 'Give a note';
    if (needNotes && outT && !(l.outNote ?? '').trim()) e.outNote = 'Give a note';
    if (Object.keys(e).length) errors[l.key] = e;
  }
  return { ok: Object.keys(errors).length === 0, errors };
}

/** The `lines` the API takes, in date order. */
export function linesPayload(lines) {
  return [...lines]
    .sort((a, b) => a.localDate.localeCompare(b.localDate))
    .map((l) => {
      const inTime = (l.inTime ?? '').trim() || null;
      const outTime = (l.outTime ?? '').trim() || null;
      return {
        localDate: l.localDate,
        inTime,
        outTime,
        outNextDay: !!(outTime && l.outNextDay),
        inNote: inTime ? (l.inNote ?? '').trim() || null : null,
        outNote: outTime ? (l.outNote ?? '').trim() || null : null,
      };
    });
}

/** "09:12", or "06:00 (next day)"; '' for no time. */
export function clockText(iso, nextDay = false) {
  const t = iso ? splitNpt(iso)?.time : null;
  return t ? `${t}${nextDay ? ' (next day)' : ''}` : '';
}

/** A time asked for a day, from the request's line: "06:00 (next day)" when the check-out falls after midnight. */
export function lineClock(line, which) {
  if (which === 'in') return clockText(line.in_time ?? line.inTime);
  return clockText(line.out_time ?? line.outTime, !!(line.out_next_day ?? line.outNextDay));
}

/**
 * What the device recorded on a day, in words: "09:12 in (terminal), no check-out"; "nothing recorded". `day` is one
 * of GET /regularisation/recorded's days, or one of the approval card's `recorded`.
 */
export function recordedText(day) {
  const punches = day?.punches ?? [];
  if (!punches.length) return 'nothing recorded';
  const word = (d) => (d === 'in' ? ' in' : d === 'out' ? ' out' : '');
  const items = punches.map((p) => `${clockText(p.at)}${word(p.direction)} (${p.sourceLabel ?? p.source})`);
  if (!punches.some((p) => p.direction === 'in') && !day.firstIn) items.unshift('no check-in');
  if (!punches.some((p) => p.direction === 'out') && !day.lastOut) items.push('no check-out');
  return items.join(', ');
}

/** A request's days in a few words: "check-in 09:20, check-out 17:40" for one day; "3 days" for more. */
export function linesText(lines) {
  if (!lines?.length) return '';
  if (lines.length > 1) return `${lines.length} days`;
  const l = lines[0];
  return [lineClock(l, 'in') && `check-in ${lineClock(l, 'in')}`, lineClock(l, 'out') && `check-out ${lineClock(l, 'out')}`]
    .filter(Boolean)
    .join(', ');
}

/**
 * The Time Requests table's rows: one per day of each request (RigoHR lists a time request's days apart), each with
 * the request's own fields. A request with no days (work from home, on duty …) is one row for its date.
 */
export function requestRows(requests) {
  return (requests ?? []).flatMap((r) => {
    const lines = r.lines?.length ? r.lines : [null];
    return lines.map((l, i) => ({ ...r, rowKey: `${r.id}:${i}`, line: l, forDate: l?.local_date ?? r.local_date }));
  });
}

/** "Step 2 of 2" for a request part-way through its chain; '' otherwise. */
export function stepText(r) {
  if (r.status !== 'pending' || !r.total_steps || r.total_steps < 2) return '';
  return `Step ${Math.min((r.step ?? 0) + 1, r.total_steps)} of ${r.total_steps}`;
}
