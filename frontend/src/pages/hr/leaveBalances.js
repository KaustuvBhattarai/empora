/** Helpers of the Current Leave Balances page (LV-12). */

/** A days figure as plain text: 12, 1.5, 0.125 (up to three decimals, no trailing zeros). */
export function plainDays(v) {
  const n = Number(v ?? 0);
  if (!Number.isFinite(n)) return '0';
  return String(Number(n.toFixed(3)));
}

/** The leave year a BS date falls in, named by the BS year it starts in (Shrawan, month 4, to Ashadh); null for no date. */
export function leaveYearOf(bs) {
  if (!bs) return null;
  return bs.month >= 4 ? bs.year : bs.year - 1;
}

/** The leave years to choose from, newest first: this one and the five before it, as `2083` with the label `2083/84`. */
export function leaveYearOptions(current, count = 6) {
  const out = [];
  for (let y = current; y > current - count; y -= 1) out.push({ value: String(y), label: `${y}/${String(y + 1).slice(-2)}` });
  return out;
}
