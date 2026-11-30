import { describe, expect, it } from 'vitest';
import { FY_MONTHS, planBody, planForm, planSummary, planValid, recalc } from './citPlans';

describe('CIT plans', () => {
  it('runs Shrawan to Ashadh', () => {
    expect(FY_MONTHS[0]).toBe('Shrawan');
    expect(FY_MONTHS[11]).toBe('Ashadh');
    expect(FY_MONTHS).toHaveLength(12);
  });
  it('recalculates the months from the amount and sends a fixed plan', () => {
    const f = { ...planForm(null, 'e1'), amount: '1500', months: recalc('1500') };
    expect(planValid(f)).toBe(true);
    const b = planBody(f, 2083);
    expect(b).toMatchObject({ employeeId: 'e1', fiscalYearStart: 2083, method: 'fixed', amount: 1500, rate: null, baseCodes: [] });
    expect(b.months).toEqual(Array(12).fill(1500));
  });
  it('sends a percent plan as a rate of the chosen heads', () => {
    const f = { ...planForm(null, 'e1'), method: 'percent', rate: '10', baseCodes: ['BASIC'] };
    expect(planValid(f)).toBe(true);
    expect(planBody(f, 2083)).toMatchObject({ method: 'percent', rate: 0.1, baseCodes: ['BASIC'], months: null, amount: null });
    expect(planValid({ ...f, baseCodes: [] })).toBe(false);
    expect(planSummary({ method: 'percent', rate: '0.1000', baseCodes: ['BASIC'] })).toBe('10% of BASIC');
  });
  it('reads a saved plan back into the form', () => {
    const f = planForm({
      employeeId: 'e1',
      method: 'fixed',
      amount: '500.00',
      months: Array(12).fill('500.00'),
      rate: null,
      baseCodes: [],
    });
    expect(f.months).toHaveLength(12);
    expect(planValid({ ...f, months: [...f.months.slice(0, 11), ''] })).toBe(false);
  });
});
