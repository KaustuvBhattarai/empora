/** Declaration hints that read the caps of the tax.deductions rule in force for the year (PP-20). */
export const donationHint = (l) =>
  `Deductible up to the lower of NPR ${Number(l?.donationCap ?? 100000).toLocaleString('en-IN')} and ${Number(l?.donationFraction ?? 0.05) * 100}% of taxable income`;

export const medicalHint = (l) =>
  `${Number(l?.medicalCreditRate ?? 0.15) * 100}% tax credit, up to NPR ${Number(l?.medicalCreditCap ?? 1500).toLocaleString('en-IN')}`;
