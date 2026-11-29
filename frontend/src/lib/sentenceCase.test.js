import { describe, expect, it } from 'vitest';
import { sentenceCase } from './sentenceCase';

describe('sentence case for labels (UX-017)', () => {
  it.each([
    ['Employee List', 'Employee list'],
    ['Leave Requests', 'Leave requests'],
    ['HR Operations', 'HR operations'],
    ['Knowledge, Skills and Other Abilities (KSAs)', 'Knowledge, skills and other abilities (KSAs)'],
    ['Know Your Employee (KYE)', 'Know your employee (KYE)'],
    ['Loan and Advances (Legacy)', 'Loan and advances (legacy)'],
    ['Service Period – PMS', 'Service period – PMS'],
    ['Pre-Payroll Attendance Check', 'Pre-payroll attendance check'],
    ['Add-on Pay', 'Add-on pay'],
    ['PayDay Loan', 'PayDay loan'],
    ['Employee Appreciations (Vibes)', 'Employee appreciations (Vibes)'],
    ['Monthly CIT Table', 'Monthly CIT table'],
    ['Leave & Time', 'Leave & time'],
    ['Scheduled vs Actuals', 'Scheduled vs actuals'],
    ['Nepali Calendar Settings', 'Nepali calendar settings'],
    ['Request time off', 'Request time off'],
    ['Dashboard', 'Dashboard'],
  ])('%s -> %s', (from, to) => {
    expect(sentenceCase(from)).toBe(to);
  });

  it('leaves what is not a string alone', () => {
    expect(sentenceCase(null)).toBeNull();
    expect(sentenceCase('')).toBe('');
  });
});
