import { describe, expect, it } from 'vitest';
import { MANUAL_DAY_FIELDS, manualPayDays } from './manualMonth';

describe('manual attendance record (AT-21)', () => {
  it('pays the month days less the deducted days', () => {
    expect(manualPayDays(30, 2)).toBe(28);
    expect(manualPayDays(31, 1.5)).toBe(29.5);
    expect(manualPayDays(30, '')).toBe(30);
    expect(manualPayDays(30, 40)).toBe(0);
    expect(manualPayDays(29, 0.25)).toBe(28.75);
  });

  it("keeps Rigo's fields, Deducted days first and required", () => {
    expect(MANUAL_DAY_FIELDS.map((f) => f.label)).toEqual([
      'Deducted days',
      'Present days',
      'Paid leave days',
      'Unpaid leave days',
      'Absent days',
    ]);
    expect(MANUAL_DAY_FIELDS.filter((f) => f.required).map((f) => f.key)).toEqual(['deductedDays']);
  });
});
