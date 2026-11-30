/** The late check-in reminder (AT-14): Rigo's Reminders › Automation › Late check-ins. */

export const LATE_REMINDER_DEFAULT = { enabled: false, at: '10:30', onWeeklyOff: false, onHolidays: false, email: true };

/** The lateReminder part of notifications.policy with the defaults filled in. */
export function reminderRule(policy) {
  return { ...LATE_REMINDER_DEFAULT, ...(policy?.lateReminder ?? {}) };
}

/** '14:05' as Rigo shows a time: '2:05 PM'. */
export function clockLabel(hhmm) {
  const [h, m] = String(hhmm ?? '')
    .split(':')
    .map((x) => Number(x));
  if (!Number.isFinite(h) || !Number.isFinite(m)) return '';
  return `${h % 12 || 12}:${String(m).padStart(2, '0')} ${h < 12 ? 'AM' : 'PM'}`;
}

/** The live line under Send at. */
export function batchText(rule) {
  if (!rule.enabled) return 'Off. No late check-in reminders are sent.';
  const t = clockLabel(rule.at);
  return t ? `One batch at ${t} to everyone who checked in late that day.` : 'Choose a time.';
}

/** Insert `{Name}` into text at the cursor (replacing a selection); returns the new text and where the cursor goes. */
export function insertPlaceholder(text, name, start = text.length, end = start) {
  const token = `{${name}}`;
  const a = Math.max(0, Math.min(start, text.length));
  const b = Math.max(a, Math.min(end, text.length));
  return { text: text.slice(0, a) + token + text.slice(b), cursor: a + token.length };
}

/** Placeholders written in the text that the template does not offer. */
export function unknownPlaceholders(text, allowed) {
  const out = new Set();
  for (const m of String(text ?? '').matchAll(/\{([A-Za-z]+)\}/g)) if (!allowed.includes(m[1])) out.add(m[1]);
  return [...out].sort();
}
