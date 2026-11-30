/* Children's education fee entries (server: empora/payroll/education_fee.py), in Rigo's state names. */

export const FEE_STATES = {
  request: { tone: 'warning', label: 'Request' },
  recommended: { tone: 'info', label: 'Recommended' },
  approved: { tone: 'success', label: 'Approved' },
  assigned: { tone: 'success', label: 'Assigned' },
  rejected: { tone: 'danger', label: 'Rejected' },
  cancelled: { tone: 'neutral', label: 'Cancelled' },
};

export const feeState = (s) => FEE_STATES[s] ?? { tone: 'neutral', label: s ?? '—' };

/** "2026-08-01 (+1)": the first payment date and how many more lines the entry has. */
export function paymentDateText(entry) {
  const n = entry?.payments?.length ?? 0;
  if (!n) return '—';
  return n > 1 ? `${entry.firstPaidOn} (+${n - 1})` : entry.firstPaidOn;
}

/** Payment lines ready to send: dated, with an amount above 0. */
export function cleanPayments(lines) {
  return (lines ?? [])
    .filter((l) => l.paidOn && Number(l.amount) > 0)
    .map((l) => ({ paidOn: l.paidOn, amount: Number(l.amount).toFixed(2) }));
}

export const fyLabel = (y) => `${y}/${String(y + 1).slice(-2)}`;
