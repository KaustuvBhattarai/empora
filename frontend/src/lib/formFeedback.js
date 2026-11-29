/**
 * The pure parts of form feedback (UX-005), kept apart from React so they can be unit-tested: which problems count,
 * what the summary for screen readers says, and how a field's accessible name reads without its required mark.
 */
import { fieldErrors, sentence } from './errors';

/** Only the entries that hold a message: `{ reason: 'Say why', typeId: null }` -> `{ reason: 'Say why' }`. */
export function problemsOf(found) {
  const out = {};
  for (const [k, v] of Object.entries(found ?? {})) if (v) out[k] = typeof v === 'string' ? sentence(v) : v;
  return out;
}

/** The field errors in a server answer, or null when it names no field (the message then belongs to the form). */
export function serverProblems(e) {
  const found = fieldErrors(e);
  return Object.keys(found).length ? found : null;
}

/** A label as read aloud: "Leave type *" -> "Leave type". */
export function plainLabel(text) {
  return String(text ?? '')
    .replace(/\s*\*\s*$/, '')
    .replace(/\s+/g, ' ')
    .trim();
}

/** "2 fields need attention: Leave type, Reason." (the list is left out when no names are known). */
export function summaryText(names) {
  const list = names.filter(Boolean);
  const n = Math.max(list.length, 1);
  const head = n === 1 ? '1 field needs attention' : `${n} fields need attention`;
  return list.length ? `${head}: ${list.join(', ')}.` : `${head}.`;
}
