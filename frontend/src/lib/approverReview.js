/*
 * Approver update (EV-14), as RigoHR's Approver Update: approvers to review (named approvers who left, are leaving or
 * changed designation), Replace approver, and the update history.
 */
import { plural } from './format';

const REASON = {
  left: 'Left the company',
  inactive: 'Account switched off',
  exit: 'Exit in progress',
  designation: 'Designation changed',
};

/** Why an approver is on the review list, in words. */
export function reasonText(r) {
  const base = REASON[r?.kind] ?? r?.kind ?? '';
  return r?.detail ? `${base}: ${r.detail}` : base;
}

const PARTS = [
  ['flows', 'flow step', 'flow steps'],
  ['groups', 'group', 'groups'],
  ['delegations', 'delegation', 'delegations'],
  ['requests', 'waiting request', 'waiting requests'],
];

/** "2 flow steps, 1 group and 3 waiting requests" for what a replacement changed (or where someone is named). */
export function changeSummary(changes) {
  const parts = PARTS.filter(([k]) => (changes?.[k] ?? 0) > 0).map(([k, one, many]) => plural(changes[k], one, many));
  if (!parts.length) return 'Nothing named them';
  if (parts.length === 1) return parts[0];
  return `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}`;
}

/** The replacement choices: active users other than the approver being replaced. */
export function replacementOptions(users, fromId) {
  return (users ?? []).filter((u) => u.status === 'active' && u.id !== fromId).map((u) => ({ value: u.id, label: u.name }));
}

/** Whether the Replace approver form can be sent. */
export function replaceReady({ fromUserId, toUserId, note }) {
  return !!fromUserId && !!toUserId && fromUserId !== toUserId && (note ?? '').trim().length >= 3;
}
