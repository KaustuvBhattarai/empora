/** Helpers for add-on pay (PP-15): Rigo's New add-on pay, its tax choice and how a run is named. */

/** Rigo's "Additional tax recovery" options; "Distribute now and remaining months" is Rigo's recommended one. */
export const TAX_CHOICES = [
  {
    value: 'distribute',
    label: 'Distribute now and remaining months',
    hint: 'Recommended. The tax this payment causes is split over the months left in the year, starting now.',
  },
  { value: 'full', label: 'Recover in full now', hint: 'All of the tax this payment causes is withheld from it.' },
  {
    value: 'defer',
    label: 'Recover in later months',
    hint: 'Nothing is withheld now; the following monthly payrolls recover its tax with the rest of the year’s.',
  },
];

const TYPE = {
  regular: 'Regular',
  supplementary: 'Supplementary',
  arrears: 'Arrears',
  off_cycle: 'Off-cycle',
  final_settlement: 'Final settlement',
  bonus: 'Bonus',
};

export const runTypeName = (t) => TYPE[t] ?? String(t ?? '').replace(/_/g, ' ');

/** A run's name as lists and payslips show it: its own ("Dashain Bonus"), else its type. */
export const runTitle = (run) => (run?.name ? run.name : runTypeName(run?.run_type));

export const taxChoiceText = (v) => TAX_CHOICES.find((c) => c.value === v)?.label ?? 'As in Payroll settings';

/** Why the sheet cannot be sent yet, or null. */
export function addOnProblem({ name, overrideMissing }) {
  const n = (name ?? '').trim();
  if (!n) return 'Give the add-on a name, such as Dashain Bonus.';
  if (n.length > 120) return 'Keep the name to 120 characters.';
  if (overrideMissing) return 'Say why this projected month is paid now.';
  return null;
}

/** The create-run body for an add-on (an off-cycle run with a name). */
export function addOnBody({ periodId, name, note, showOnPayslip, taxRecovery, festivalRuleId, override }) {
  return {
    periodId,
    runType: 'off_cycle',
    name: name.trim(),
    showOnPayslip: showOnPayslip !== false,
    taxRecovery: taxRecovery || 'distribute',
    ...(note && note.trim() ? { notes: note.trim() } : {}),
    ...(festivalRuleId ? { festivalRuleId } : {}),
    ...(override ? { projectedOverride: override } : {}),
  };
}
