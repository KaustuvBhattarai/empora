import { describe, expect, it } from 'vitest';
import { capHints } from './taxCaps';

describe('declaration hints', () => {
  it('reads the donation cap of the rule in force, not a fixed figure', () => {
    const h = capHints({ donationCap: '300000', donationFraction: '0.05', lifePremiumCap: '40000' });
    expect(h.donation).toContain('NPR 3,00,000');
    expect(h.donation).toContain('5%');
    expect(h.lifePremium).toBe('Deductible up to NPR 40,000 a year');
  });

  it('says when housing insurance and education fees are not deductible yet', () => {
    const h = capHints({ housingInsuranceCap: null, educationFee: null });
    expect(h.housingPremium).toMatch(/Not deductible/);
    expect(h.educationFee).toMatch(/Not deductible/);
  });

  it('shows the rate and cap of the education fee rule', () => {
    const h = capHints({ housingInsuranceCap: '10000', educationFee: { rate: '0.25', cap: '25000' } });
    expect(h.educationFee).toBe('25% of the fees paid, up to NPR 25,000 a year');
    expect(h.housingPremium).toContain('NPR 10,000');
  });
});
