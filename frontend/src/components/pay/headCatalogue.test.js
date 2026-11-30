import { describe, expect, it } from 'vitest';
import { filterHeads, methodOptions, methodText, taxPaymentText, taxText, treatmentText, unpaidLeaveText } from './headCatalogue';

const heads = [
  { code: 'BASIC', name_en: 'Basic salary', type: 'earning', active: true, taxable: true, method: 'fixed', depends_on_payment_days: true },
  { code: 'OT', name_en: 'Overtime', type: 'earning', active: true, taxable: true, method: 'variable', tax_treatment: 'one_time' },
  { code: 'OLD', name_en: 'Old allowance', type: 'earning', active: false, taxable: false, method: 'fixed' },
  { code: 'TDS', name_en: 'Income tax', type: 'deduction', active: true, taxable: false, method: 'calculated' },
  { code: 'SSF_ER', name_en: 'SSF employer', type: 'employer_contribution', active: true, method: 'calculated' },
];

describe('head catalogue', () => {
  it('splits incomes, deductions and the rest, active and archived', () => {
    expect(filterHeads(heads).map((c) => c.code)).toEqual(['BASIC', 'OT']);
    expect(filterHeads(heads, { state: 'archived' }).map((c) => c.code)).toEqual(['OLD']);
    expect(filterHeads(heads, { kind: 'deductions' }).map((c) => c.code)).toEqual(['TDS']);
    expect(filterHeads(heads, { kind: 'other' }).map((c) => c.code)).toEqual(['SSF_ER']);
  });

  it('searches code and name, and filters by method', () => {
    expect(filterHeads(heads, { q: 'over' }).map((c) => c.code)).toEqual(['OT']);
    expect(filterHeads(heads, { q: ' basic ' }).map((c) => c.code)).toEqual(['BASIC']);
    expect(filterHeads(heads, { method: 'variable' }).map((c) => c.code)).toEqual(['OT']);
    expect(methodOptions(heads).map((o) => o.label)).toEqual(['Calculated', 'Fixed', 'Variable']);
    expect(methodText('daily_rate')).toBe('Daily rate');
  });

  it('writes the settings in Rigo’s words', () => {
    const [basic, ot, old, tds] = heads;
    expect([taxText(basic), taxText(old), taxText(tds)]).toEqual(['Taxable', 'Not taxable', '—']);
    expect([unpaidLeaveText(basic), unpaidLeaveText(ot)]).toEqual(['Deducted', 'Not deducted']);
    expect([treatmentText(basic), treatmentText(ot), treatmentText(old)]).toEqual(['Regular', 'One time', '—']);
    expect([taxPaymentText(basic), taxPaymentText({ ...ot, tax_on_payment: true })]).toEqual(['Annual calculation', 'On payment']);
  });
});
