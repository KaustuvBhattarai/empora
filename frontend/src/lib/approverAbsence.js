/*
 * Approver absences (EV-15), as RigoHR's Approver Absence: absent approvers (Confirmed once the leave is approved,
 * Potential while it waits), replacement approvers, the replacement history and End substitution.
 */

const ABSENCE = {
  confirmed: { label: 'Confirmed', tone: 'success' },
  potential: { label: 'Potential', tone: 'warning' },
};

const DELEGATION = {
  active: { label: 'Active', tone: 'success' },
  upcoming: { label: 'Upcoming', tone: 'info' },
  ended: { label: 'Ended', tone: 'neutral' },
  cancelled: { label: 'Ended early', tone: 'neutral' },
};

export const WINDOWS = [
  { value: '7', label: 'Next 7 days' },
  { value: '30', label: 'Next 30 days' },
  { value: '60', label: 'Next 60 days' },
  { value: '90', label: 'Next 90 days' },
];

export function absenceState(v) {
  return ABSENCE[v] ?? { label: v ?? '—', tone: 'neutral' };
}

export function delegationState(v) {
  return DELEGATION[v] ?? { label: v ?? '—', tone: 'neutral' };
}

/** The replacements still running or to come (the Replacement approvers list), soonest first. */
export function currentReplacements(rows, today) {
  return (rows ?? []).filter((r) => !r.cancelled_at && r.to_date >= today).sort((a, b) => a.from_date.localeCompare(b.from_date));
}

/** The Set replacement form for an absent approver: their leave's dates; empty otherwise. */
export function replacementForm(absence) {
  return {
    userId: absence?.userId ?? null,
    delegateId: null,
    from: absence?.from ?? null,
    to: absence?.to ?? null,
    note: absence ? `${absence.leaveType ?? 'Leave'}` : '',
  };
}

/** Whether the form can be sent: an approver, someone else to replace them, and dates in order. */
export function replacementReady(f) {
  return !!f.userId && !!f.delegateId && f.userId !== f.delegateId && !!f.from && !!f.to && f.from <= f.to;
}
