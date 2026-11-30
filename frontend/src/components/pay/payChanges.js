import { fmtMoney } from '../../lib/format';

const amt = (v) => fmtMoney(v, { currency: false });

/*
 * The pay changes of a pay run's period (server: empora/payroll/pay_events.py), as Rigo's first step "Pay Change"
 * shows them: Approved and Pending tabs, one row per person and event.
 */

/** "BASIC 40,000.00 → 45,000.00; GRADE added 2,000.00"; an empty string when nothing changed. */
export function changeText(changes) {
  return (changes ?? [])
    .map((c) => {
      if (c.before == null && c.after != null) return `${c.code} added ${amt(c.after)}`;
      if (c.after == null && c.before != null) return `${c.code} removed (was ${amt(c.before)})`;
      return `${c.code} ${amt(c.before)} → ${amt(c.after)}`;
    })
    .join('; ');
}

/** The tone of a pay change's status (dot colour). */
export function changeTone(status) {
  return status === 'pending' ? 'warning' : 'success';
}

/** Where a row's link goes: the request or exit that decides it, or nothing. */
export function changeLink(row) {
  return row?.link ?? null;
}
