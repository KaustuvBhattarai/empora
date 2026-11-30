// Festival allowance rules (PS-4): the days a rule leaves out of the days of service it counts, as Rigo's
// "Days to deduct for Workdays calculation" (Unpaid Leaves days, Absent days, Stop Payment days).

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
