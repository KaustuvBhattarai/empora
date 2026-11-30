import { describe, expect, it } from 'vitest';
import { addOnBody, addOnProblem, runTitle, taxChoiceText, TAX_CHOICES } from './addOnPay';

describe('add-on pay', () => {
  it('offers Rigo’s three tax choices, distribute first', () => {
    expect(TAX_CHOICES.map((c) => c.value)).toEqual(['distribute', 'full', 'defer']);
    expect(taxChoiceText('distribute')).toBe('Distribute now and remaining months');
    expect(taxChoiceText(undefined)).toBe('As in Payroll settings');
  });

  it('names a run by its own name, else its type', () => {
    expect(runTitle({ name: 'Dashain Bonus', run_type: 'off_cycle' })).toBe('Dashain Bonus');
    expect(runTitle({ name: null, run_type: 'off_cycle' })).toBe('Off-cycle');
    expect(runTitle({ run_type: 'final_settlement' })).toBe('Final settlement');
  });

  it('needs a name and a reason for a projected month', () => {
    expect(addOnProblem({ name: '  ' })).toMatch(/name/);
    expect(addOnProblem({ name: 'x'.repeat(121) })).toMatch(/120/);
    expect(addOnProblem({ name: 'Dashain Bonus', overrideMissing: true })).toMatch(/projected/);
    expect(addOnProblem({ name: 'Dashain Bonus' })).toBeNull();
  });

  it('builds an off-cycle run body, leaving out what is empty', () => {
    expect(addOnBody({ periodId: 'p', name: ' Dashain Bonus ', note: ' ', showOnPayslip: false, taxRecovery: 'defer' })).toEqual({
      periodId: 'p',
      runType: 'off_cycle',
      name: 'Dashain Bonus',
      showOnPayslip: false,
      taxRecovery: 'defer',
    });
    const b = addOnBody({ periodId: 'p', name: 'D', note: 'Ashwin', festivalRuleId: 'r', override: { reason: 'early' } });
    expect(b).toMatchObject({ notes: 'Ashwin', festivalRuleId: 'r', showOnPayslip: true, taxRecovery: 'distribute' });
    expect(b.projectedOverride).toEqual({ reason: 'early' });
  });
});
