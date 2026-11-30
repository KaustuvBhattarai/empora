/*
 * Declaration-form hints from the caps of the tax.deductions rule in force for the fiscal year (server:
 * payroll/tax_savings.py deduction_caps). Hard-coded figures went stale when a Finance Act changed them (B26).
 */
import { fmtMoney } from './format';

const npr = (v) => fmtMoney(v, { decimals: 0 });
const pct = (rate) => `${Number((Number(rate) * 100).toFixed(2))}%`;

export function capHints(caps) {
  const c = caps ?? {};
  const known = (v, text) => (v === null || v === undefined || v === '' ? 'Under the rules in force for the year' : text);
  return {
    lifePremium: known(c.lifePremiumCap, `Deductible up to ${npr(c.lifePremiumCap)} a year`),
    healthPremium: known(c.healthPremiumCap, `Deductible up to ${npr(c.healthPremiumCap)} a year`),
    medicalCost: known(c.medicalCreditCap, `${pct(c.medicalCreditRate ?? 0.15)} tax credit, up to ${npr(c.medicalCreditCap)}`),
    donation: known(
      c.donationCap,
      `To organisations approved by the tax office; up to ${npr(c.donationCap)} or ${pct(c.donationFraction ?? 0.05)} of taxable income (Sec 12)`,
    ),
    housingPremium: c.housingInsuranceCap
      ? `Private building insurance; deductible up to ${npr(c.housingInsuranceCap)} a year`
      : 'Not deductible this fiscal year under the approved tax rules',
    educationFee: c.educationFee
      ? `${pct(c.educationFee.rate)} of the fees paid, up to ${npr(c.educationFee.cap)} a year`
      : 'Not deductible this fiscal year under the approved tax rules',
  };
}
