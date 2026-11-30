import { describe, expect, it } from 'vitest';
import { defaultShown, remindSummary, visibleColumns } from './reportChecks';

const checks = [
  { key: 'c_dob', label: 'Date of birth', counted: true },
  { key: 'c_passport', label: 'Passport', counted: false },
  { key: 'c_citizenship', label: 'Citizenship', counted: true },
];
const columns = [
  { key: 'emp_code', header: 'Emp code' },
  { key: 'c_dob', header: 'Date of birth' },
  { key: 'c_passport', header: 'Passport' },
  { key: 'c_citizenship', header: 'Citizenship' },
  { key: 'complete', header: 'Complete (%)' },
];

describe('record and document checklists', () => {
  it('shows the counted checks at first, and every category when none is required', () => {
    expect(defaultShown(checks)).toEqual(['c_dob', 'c_citizenship']);
    expect(
      defaultShown([
        { key: 'd0', counted: false },
        { key: 'd1', counted: false },
      ]),
    ).toEqual(['d0', 'd1']);
  });

  it('draws the other columns and the checks picked', () => {
    expect(visibleColumns(columns, checks, ['c_passport']).map((c) => c.key)).toEqual(['emp_code', 'c_passport', 'complete']);
  });

  it('says what a reminder did', () => {
    expect(remindSummary({ reminded: 3, skipped: 0, recent: 0, complete: 0, noAccount: 0 })).toBe('Reminded 3 people.');
    expect(remindSummary({ reminded: 0, skipped: 3, recent: 3, complete: 0, noAccount: 0 })).toBe(
      'Nobody was reminded. 3 skipped: reminded in the last 20 hours.',
    );
    expect(remindSummary({ reminded: 1, skipped: 2, recent: 1, complete: 0, noAccount: 1 })).toBe(
      'Reminded 1 person. 2 skipped: 1 reminded in the last 20 hours, 1 no sign-in account.',
    );
  });
});
