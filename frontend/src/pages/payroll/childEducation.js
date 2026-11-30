/** The children education allowance rule (PS-24) in words, its check and the body the API takes. */

const money = (v) => Number(v || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function ruleSummary(r) {
  if (!r.enabled) return 'Off: nothing is paid.';
  const kids = `${r.maxChildren} ${Number(r.maxChildren) === 1 ? 'child' : 'children'}`;
  const age = r.maxAge ? ` under ${r.maxAge}` : '';
  const entry = r.needsFeeEntry ? ' with an approved education fee entry' : '';
  return `On: NPR ${money(r.amountPerChild)} a month for each child${age}${entry}, up to ${kids}.`;
}

export function ruleProblem(r) {
  if (r.enabled && !(Number(r.amountPerChild) > 0)) return 'Give an amount for each child to switch the allowance on.';
  if (!(Number(r.maxChildren) >= 1)) return 'Allow at least one child.';
  return null;
}

export const ruleBody = (r) => ({
  enabled: !!r.enabled,
  amountPerChild: String(r.amountPerChild || '0'),
  maxChildren: Number(r.maxChildren) || 1,
  maxAge: r.maxAge ? Number(r.maxAge) : null,
  needsFeeEntry: !!r.needsFeeEntry,
});
