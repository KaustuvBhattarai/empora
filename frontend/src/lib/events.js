/**
 * Window events between parts of the app that share no state. The Approvals count in the menu (Layout) listens for
 * APPROVALS_CHANGED, so a decision made on a page shows in the badge at once instead of at the next minute's refresh.
 */
export const APPROVALS_CHANGED = 'hj:approvals-changed';

/** A request was approved or rejected here: refresh the Approvals count now. */
export function approvalsChanged() {
  if (typeof window !== 'undefined') window.dispatchEvent(new Event(APPROVALS_CHANGED));
}
