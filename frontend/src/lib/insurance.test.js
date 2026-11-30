import { describe, expect, it } from 'vitest';
import { kindName, policyBody, policyForm, policyValid, renewBody } from './insurance';

const filled = {
  ...policyForm(null, { fy: 2083, employeeId: 'e1' }),
  insurer: ' Nepal Life ',
  policyNo: 'P-1',
  startDate: '2026-07-17',
  endDate: '2027-07-16',
  annualPremium: 25000,
};

describe('insurance policies', () => {
  it('sends a new policy', () => {
    expect(policyValid(filled)).toBe(true);
    expect(policyBody(filled)).toMatchObject({
      employeeId: 'e1',
      fiscalYearStart: 2083,
      kind: 'life',
      insurer: 'Nepal Life',
      annualPremium: 25000,
      sumAssured: null,
      paidBy: 'employee',
      paymentDate: null,
      documentFileId: null,
    });
  });
  it('refuses an end before the start and a missing premium', () => {
    expect(policyValid({ ...filled, endDate: '2026-07-01' })).toBe(false);
    expect(policyValid({ ...filled, annualPremium: '' })).toBe(false);
  });
  it('renews into the next year with new dates', () => {
    const saved = { ...filled, id: 'p1', kind: 'health', annualPremium: '15000.00' };
    const r = policyForm(saved, { renewing: true });
    expect(r).toMatchObject({ fiscalYearStart: 2084, kind: 'health', renewedFromId: 'p1', startDate: '' });
    expect(policyValid(r)).toBe(false);
    const body = renewBody({ ...r, startDate: '2027-07-17', endDate: '2028-07-16' });
    expect(body).toMatchObject({ fiscalYearStart: 2084, annualPremium: 15000, startDate: '2027-07-17' });
    expect(policyBody({ ...r, employeeId: null, startDate: '2027-07-17', endDate: '2028-07-16' })).toMatchObject({ renewedFromId: 'p1' });
  });
  it('names the kinds', () => {
    expect(kindName('housing')).toBe('Housing');
  });
});
