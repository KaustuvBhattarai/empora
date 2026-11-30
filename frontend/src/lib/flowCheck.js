/**
 * The approval check and Rigo's chains (AD-4, Rigo's Approval Rule Verification: one row per employee and type with
 * L1 to L3 and a state). Pure helpers for the Check tab and the "Import from Rigo" sheet.
 */

export const CHECK_STATES = [
  { value: 'ok', label: 'OK', tone: 'success' },
  { value: 'hr', label: 'Falls back to HR', tone: 'warning' },
  { value: 'tie', label: 'Tie', tone: 'warning' },
  { value: 'nobody', label: 'Nobody', tone: 'danger' },
];

/** The dot tone and word of a state. */
export function checkState(state) {
  return CHECK_STATES.find((s) => s.value === state) ?? { value: state, label: state ?? '—', tone: 'neutral' };
}

/** The approvers of steps 1 to 3 as text, one cell each ('—' when the chain is shorter). */
export function levelCells(row) {
  const steps = row?.steps ?? [];
  return [0, 1, 2].map((i) => (i < steps.length ? steps[i].approvers.join(', ') || 'Nobody' : '—'));
}

/** The query for the check: only the filters that are set. */
export function checkQuery(f = {}) {
  const out = {};
  for (const k of ['objectType', 'branchId', 'orgUnitId', 'designationId', 'state']) if (f[k]) out[k] = f[k];
  return out;
}

/** One line about the migration preview. */
export function planSummary(plan) {
  if (!plan) return '';
  const people = (plan.types ?? []).reduce((n, t) => n + t.people, 0);
  const types = plan.types?.length ?? 0;
  const flows = plan.flowCount ?? 0;
  return `${types} request ${types === 1 ? 'type' : 'types'}, ${people} employee chains: ${flows} ${flows === 1 ? 'flow' : 'flows'} besides the default chains.`;
}

/** Flows of a type that a person starts or approves in, when a person is chosen; all of them otherwise. */
export function flowsForPerson(flows, personFlowIds) {
  if (!personFlowIds) return flows;
  return flows.filter((f) => personFlowIds.has(f.id));
}
