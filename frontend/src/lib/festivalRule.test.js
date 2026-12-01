import { describe, expect, it } from 'vitest';
import { countFromText, deductedSentence, eligibilityText } from './festivalRule';

describe('eligibilityText', () => {
  it('reads the payment month when the rule names no other month, as every rule did before', () => {
    expect(eligibilityText({ bsMonth: 5, eligibilityDay: 1, eligibilityMonth: null })).toBe('1 Bhadra');
  });

  it('reads another month, and a festival day with the month and day used in other years', () => {
    const r = { bsMonth: 5, eligibilityDay: 25, eligibilityMonth: 6 };
    expect(eligibilityText(r)).toBe('25 Ashwin');
    const days = [{ key: 'ghatasthapana', name: 'Ghatasthapana' }];
    expect(eligibilityText({ ...r, eligibilityFestival: 'ghatasthapana' }, days)).toBe(
      'Ghatasthapana (25 Ashwin in years the calendar has no date for it)',
    );
  });
});

describe('countFromText', () => {
  it('counts from joining unless the rule counts from the last branch transfer or rejoining', () => {
    expect(countFromText({ countFrom: 'join' })).toBe('joining');
    expect(countFromText({ countFrom: 'last_transfer' })).toBe('joining, or the last branch transfer or rejoining when later');
  });
});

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
