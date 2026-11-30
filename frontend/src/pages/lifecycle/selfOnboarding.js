/**
 * HR's self-onboarding list (people/onboarding.py hr_list): each person's status as a dot and a word, what is left,
 * what HR can excuse, and what "Ask to complete" did, in one line.
 */

export const ONBOARDING_STATUS = {
  pending: { tone: 'warning', label: 'Waiting for the employee' },
  submitted: { tone: 'info', label: 'Waiting for HR' },
  complete: { tone: 'success', label: 'Complete' },
  waived: { tone: 'neutral', label: 'Waived' },
};

const people = (n) => `${n} ${n === 1 ? 'person' : 'people'}`;

/** What is left, in a few words: the missing items, else what waits for HR, else nothing. */
export function leftToDo(row) {
  if (row.status === 'waived') return row.waiveReason ? `Waived: ${row.waiveReason}` : 'Waived';
  if (row.missing?.length) return row.missing.join(', ');
  if (row.waitingForHr?.length) return `For HR to check: ${row.waitingForHr.join(', ')}`;
  return row.status === 'pending' ? 'Everything filled in; not yet submitted' : 'Nothing';
}

/** How long it has waited: "Today", "1 day", "12 days"; nothing once it is finished. */
export function waitingFor(days) {
  if (days == null) return '—';
  if (days <= 0) return 'Today';
  return `${days} ${days === 1 ? 'day' : 'days'}`;
}

/** The items HR can excuse one by one: those the person still has to give. */
export const waivable = (row) => (row?.items ?? []).filter((i) => i.state === 'missing');

/** Who can be reminded: those the employee still has to act on. */
export const remindable = (row) => row.status === 'pending';

/** What "Ask to complete" did, in one line. */
export function askSummary(r) {
  const parts = [r.asked ? `Asked ${people(r.asked)}; they see it at their next sign-in.` : 'Nobody was asked.'];
  const why = [
    [r.alreadyOpen, 'already onboarding'],
    [r.complete, 'with nothing missing'],
  ].filter(([n]) => n > 0);
  if (why.length) parts.push(`Not asked: ${why.map(([n, w]) => `${n} ${w}`).join(', ')}.`);
  if (r.noAccount) parts.push(`${people(r.noAccount)} without a sign-in account yet will see it when they get one.`);
  return parts.join(' ');
}
