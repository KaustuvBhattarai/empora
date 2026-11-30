import { describe, expect, it } from 'vitest';
import { amountLabel, inputValueText, rateBasisValue, unitsOk, unitsSource, unitsWord } from './rateHeads';

describe('rate heads', () => {
  it('labels the salary amount of a rate head as its rate', () => {
    expect(amountLabel('SITE_DAY', 'day')).toBe('SITE_DAY, rate a day (NPR)');
    expect(amountLabel('TUTOR', 'hour')).toBe('TUTOR, rate an hour (NPR)');
    expect(amountLabel('BASIC', null)).toBe('BASIC');
    expect(unitsWord('unit')).toBe('units');
    expect(unitsSource('day')).toBe('Days from attendance, or from a pay run input.');
    expect(unitsSource('unit')).toBe('Units from pay run inputs.');
  });

  it('shows an input as units or an amount', () => {
    const money = (v) => `NPR ${v}`;
    expect(inputValueText({ units: '12.50', amount: '0.00' }, 'hour', money)).toBe('12.5 hours');
    expect(inputValueText({ units: null, amount: '500.00' }, null, money)).toBe('NPR 500.00');
  });

  it('checks units and the basis sent', () => {
    expect([unitsOk('3'), unitsOk('0.5'), unitsOk('0'), unitsOk('-1'), unitsOk('1.234'), unitsOk('')]).toEqual([
      true,
      true,
      false,
      false,
      false,
      false,
    ]);
    expect([rateBasisValue('none'), rateBasisValue('day'), rateBasisValue(undefined)]).toEqual([null, 'day', null]);
  });
});
