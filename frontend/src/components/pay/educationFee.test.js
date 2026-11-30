import { describe, expect, it } from 'vitest';
import { cleanPayments, feeState, fyLabel, paymentDateText } from './educationFee';

describe('education fee entries', () => {
  it("uses Rigo's state names", () => {
    expect(feeState('request').label).toBe('Request');
    expect(feeState('recommended').label).toBe('Recommended');
    expect(feeState('assigned').label).toBe('Assigned');
  });

  it('shows the first payment date and the count of the others', () => {
    expect(paymentDateText({ firstPaidOn: '2026-08-01', payments: [{}, {}, {}] })).toBe('2026-08-01 (+2)');
    expect(paymentDateText({ firstPaidOn: '2026-08-01', payments: [{}] })).toBe('2026-08-01');
    expect(paymentDateText({ payments: [] })).toBe('—');
  });

  it('sends only complete payment lines', () => {
    expect(
      cleanPayments([
        { paidOn: '2026-08-01', amount: 70000 },
        { paidOn: '', amount: 10 },
        { paidOn: '2026-09-01', amount: 0 },
      ]),
    ).toEqual([{ paidOn: '2026-08-01', amount: '70000.00' }]);
    expect(fyLabel(2083)).toBe('2083/84');
  });
});
