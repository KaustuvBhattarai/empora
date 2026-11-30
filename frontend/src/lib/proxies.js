/**
 * Access authority (CH-15): who may file requests for a person (GET /people/:id/proxies) and what they may file.
 */

export const PROXY_SCOPES = [
  { value: 'leave', label: 'Leave' },
  { value: 'attendance', label: 'Attendance corrections' },
  { value: 'overtime', label: 'Overtime' },
];

/** "Leave and attendance corrections", "Leave, attendance corrections and overtime". */
export function scopeWords(scopes = []) {
  const words = PROXY_SCOPES.filter((s) => scopes.includes(s.value)).map((s, i) => (i === 0 ? s.label : s.label.toLowerCase()));
  if (words.length <= 1) return words[0] ?? '—';
  return `${words.slice(0, -1).join(', ')} and ${words[words.length - 1]}`;
}

/** The dot-and-word status of a proxy row (state: current, upcoming, ended, removed). */
export const PROXY_STATE = {
  current: { tone: 'success', label: 'Current' },
  upcoming: { tone: 'info', label: 'Not started' },
  ended: { tone: 'neutral', label: 'Ended' },
  removed: { tone: 'neutral', label: 'Removed' },
};

/** A row HR can still remove (it gives access now or later). */
export const removable = (row) => row.state === 'current' || row.state === 'upcoming';
