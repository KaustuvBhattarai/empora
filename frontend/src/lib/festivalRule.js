// Festival allowance rules (PS-4): the days a rule leaves out of the days of service it counts, as Rigo's
// "Days to deduct for Workdays calculation" (Unpaid Leaves days, Absent days, Stop Payment days), and the rule's
// eligibility date (Rigo's "Eligibility date": a day of the payment month, of another month, or a festival day).
import { BS_MONTH_NAMES_EN } from './bs-calendar';

const DEDUCTIONS = [
  ['deductUnpaid', 'unpaid leave'],
  ['deductAbsent', 'absent days'],
  ['deductStopPay', 'stopped pay'],
];

/** The rule's deductions as a sentence for its card. */
export function deductedSentence(r) {
  const kinds = DEDUCTIONS.filter(([k]) => r[k]).map(([, label]) => label);
  if (!kinds.length) return 'Every day of service counts.';
  const list = kinds.length === 1 ? kinds[0] : `${kinds.slice(0, -1).join(', ')} and ${kinds[kinds.length - 1]}`;
  return `Days of ${list} are not counted.`;
}

/** The eligibility date in words: "1 Bhadra", "25 Ashwin", or "Ghatasthapana (25 Ashwin in other years)". */
export function eligibilityText(r, festivalDays = []) {
  const day = `${r.eligibilityDay} ${BS_MONTH_NAMES_EN[(r.eligibilityMonth || r.bsMonth) - 1]}`;
  if (!r.eligibilityFestival) return day;
  const name = festivalDays.find((d) => d.key === r.eligibilityFestival)?.name ?? r.eligibilityFestival;
  return `${name} (${day} in years the calendar has no date for it)`;
}

/** Where the days of service are counted from, in words. */
export function countFromText(r) {
  return r.countFrom === 'last_transfer' ? 'joining, or the last branch transfer or rejoining when later' : 'joining';
}
