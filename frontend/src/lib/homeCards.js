import { dualDate, plural } from './format';

/**
 * Rigo's quick request buttons on the employee dashboard (docs/rigo-parity CH-25). Each one only opens its form on
 * its own page; nothing is sent from Home. `page` is the route checked for access.
 */
export const QUICK_REQUESTS = [
  { key: 'leave', label: 'Leave request', to: '/me/leave?request=true', page: '/me/leave' },
  { key: 'time', label: 'Time request', to: '/me/attendance?correct=1', page: '/me/attendance' },
  { key: 'overtime', label: 'Overtime request', to: '/me/attendance/overtime?request=true', page: '/me/attendance/overtime' },
  { key: 'travel', label: 'Travel request', to: '/me/claims/travel?request=true', page: '/me/claims/travel' },
];

/** The quick requests this person can open. */
export function quickRequests(canOpen) {
  return QUICK_REQUESTS.filter((q) => canOpen(q.page));
}

/** The next holidays with their BS date first and the AD date after it. */
export function holidayLines(holidays) {
  return (holidays ?? []).map((h) => {
    const d = dualDate(h.date);
    return { key: `${h.date}-${h.name}`, name: h.name, bs: d.bsLong, ad: d.ad, optional: !!h.optional };
  });
}

function when(daysAway) {
  if (daysAway === 0) return 'today';
  if (daysAway === 1) return 'tomorrow';
  return `in ${daysAway} days`;
}

/** "Birthday tomorrow", "5 years at work in 3 days". */
export function eventText(e) {
  if (e.kind === 'birthday') return `Birthday ${when(e.daysAway)}`;
  return `${plural(e.years, 'year')} at work ${when(e.daysAway)}`;
}

/** How many requests wait for the person's decision. */
export function waitingText(n) {
  return n ? `${n === 1 ? 'request waits' : 'requests wait'} for your decision` : 'Nothing waits for your decision';
}
