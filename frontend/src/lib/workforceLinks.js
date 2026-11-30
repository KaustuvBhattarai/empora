/*
 * Where each figure of the Core HR dashboard opens (docs/rigo-parity CH-21): the list filtered so that it holds
 * exactly the people or requests counted. Unit-tested in workforceLinks.test.js.
 */
import { withFilters } from './useUrlFilters';

/** The employees list showing the active people of one job status slice (a category, Probation or Not set). */
export function jobStatusPath(slice) {
  const value = slice.categoryId ?? slice.key;
  return withFilters('/employees', { status: 'active', workerCategoryId: value });
}

export const genderPath = (gender) => withFilters('/employees', { status: 'active', gender });
export const maritalPath = (civilStatus) => withFilters('/employees', { status: 'active', civilStatus });

/** Joined or left in the last 30 days: everyone, whatever their status now. */
export function movesPath(kind, last30) {
  const [from, to] = kind === 'hires' ? ['joinedFrom', 'joinedTo'] : ['exitedFrom', 'exitedTo'];
  return withFilters('/employees', { status: 'all', [from]: last30.from, [to]: last30.to });
}

export const contractsEndingPath = () => withFilters('/relations/milestones', { list: 'contract_end', within: '30' });

/** A request row's list: one kind opens the approval tracker (EV-7) on that request type's pending requests; Other
 * opens the tracker; Grievance the relations desk. */
export function requestPath(row) {
  if (row.key === 'grievance') return '/relations';
  if (row.key === 'other') return withFilters('/approvals', { view: 'tracker' });
  if (!row.kinds?.length) return undefined;
  return withFilters('/approvals', { view: 'tracker', objectType: row.kinds[0] });
}

/** Rigo's marital status words, in its order. */
export const MARITAL = [
  ['single', 'Single'],
  ['married', 'Married'],
  ['divorced', 'Divorced'],
  ['widow', 'Widow'],
  ['widower', 'Widower'],
];

/** "n (p%)": a count and its share of the whole, as plain text (no percentage pills). */
export function countShare(n, total) {
  return `${Number(n ?? 0).toLocaleString('en-IN')} (${sharePct(n, total)}%)`;
}

/** A share of the whole in per cent, with two decimals as Rigo writes it (Female 32 (13.97%)). */
export function sharePct(n, total) {
  return total ? Math.round((n / total) * 10000) / 100 : 0;
}

/** Celebrations for the chosen period: today, tomorrow, the next 7 days or all that are coming. */
export function celebrationsIn(people, when) {
  if (when === 'today') return people.filter((p) => p.daysAway === 0);
  if (when === 'tomorrow') return people.filter((p) => p.daysAway === 1);
  if (when === 'week') return people.filter((p) => p.daysAway >= 0 && p.daysAway <= 7);
  return people;
}
