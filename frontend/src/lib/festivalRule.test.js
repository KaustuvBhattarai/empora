import { describe, expect, it } from 'vitest';
import { deductedSentence } from './festivalRule';

describe('deductedSentence', () => {
  it('says every day counts when nothing is deducted, as HKU has it in Rigo', () => {
    expect(deductedSentence({ deductUnpaid: false, deductAbsent: false, deductStopPay: false })).toBe('Every day of service counts.');
  });

  it('names one, two or three kinds of days', () => {
    expect(deductedSentence({ deductUnpaid: true })).toBe('Days of unpaid leave are not counted.');
    expect(deductedSentence({ deductUnpaid: true, deductAbsent: true })).toBe('Days of unpaid leave and absent days are not counted.');
    expect(deductedSentence({ deductUnpaid: true, deductAbsent: true, deductStopPay: true })).toBe(
      'Days of unpaid leave, absent days and stopped pay are not counted.',
    );
  });
});
