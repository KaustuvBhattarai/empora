/*
 * Rigo's Accounts & Tax fields (server: empora/payroll/pay_profile.py). Yes/No flags are three-way: a flag Rigo never
 * set stays blank, apart from an explicit No.
 */

export const FLAG_FIELDS = [
  ['localEmployee', 'Local employee'],
  ['doNotCalculateTax', 'Do not calculate tax'],
  ['doNotCalculateSalary', 'Do not calculate salary'],
  ['incomeFromOtherSources', 'Income from other sources'],
  ['citEnabled', 'CIT'],
  ['ssfEnabled', 'SSF'],
  ['pfEnabled', 'PF'],
];

export const PAY_THROUGH = { bank: 'Bank deposit', cash: 'Cash', cheque: 'Cheque' };
export const TAX_PAID_AS = { single: 'Single', couple: 'Couple' };

/** A three-way flag as text: "Yes", "No" or blank ("—"); enrolment flags read "Enabled" / "Disabled" as in Rigo. */
export function flagText(key, value) {
  const enrol = key === 'citEnabled' || key === 'ssfEnabled' || key === 'pfEnabled';
  if (value === true) return enrol ? 'Enabled' : 'Yes';
  if (value === false) return enrol ? 'Disabled' : 'No';
  return '—';
}

/** The select value of a three-way flag ('yes' | 'no' | '') and back. */
export const flagToSelect = (v) => (v === true ? 'yes' : v === false ? 'no' : '');
export const selectToFlag = (v) => (v === 'yes' ? true : v === 'no' ? false : null);
