/** Helpers for e-mailing and downloading a run's payslips (PP-16). */

export const MAIL_STATES = ['all', 'sent', 'not_sent', 'failed'];
const NAMES = { all: 'All', sent: 'Sent', not_sent: 'Not sent', failed: 'Failed' };

/** "Sent", or with counts for the filter: "Sent · 12" ("All" adds them up). */
export function mailStateText(state, counts) {
  const name = NAMES[state] ?? state;
  if (!counts) return name;
  const n = state === 'all' ? Object.values(counts).reduce((a, b) => a + b, 0) : counts[state];
  return n === undefined ? name : `${name} · ${n}`;
}

export function mailStateTone(state) {
  return state === 'sent' ? 'success' : state === 'failed' ? 'danger' : 'neutral';
}

/** The query for the list and the file: the placement filters, and the state unless All. */
export function mailParams(filters, state) {
  const p = {};
  for (const [k, v] of Object.entries(filters ?? {})) if (v !== null && v !== undefined && v !== '') p[k] = v;
  if (state && state !== 'all') p.state = state;
  return p;
}

/** The toast after Send. */
export function sendText(r) {
  const sent = `${r.sent} payslip${r.sent === 1 ? '' : 's'} e-mailed`;
  return r.notSent ? `${sent}; ${r.notSent} without an e-mail address not sent.` : `${sent}.`;
}
