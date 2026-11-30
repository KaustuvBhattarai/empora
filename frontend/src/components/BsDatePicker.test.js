import { describe, expect, it } from 'vitest';
import { fmtAd, fmtGregorian } from '../lib/format';
import { fieldText } from './BsDatePicker';

describe('date field text (CH-24)', () => {
  it('shows the date in both calendars, the one chosen first', () => {
    expect(fieldText('2026-10-14', 'bs', 'long')).toBe(`${fmtAd('2026-10-14')} · ${fmtGregorian('2026-10-14')}`);
    expect(fieldText('2026-10-14', 'ad', 'long')).toBe(`${fmtGregorian('2026-10-14')} · ${fmtAd('2026-10-14')}`);
  });

  it('keeps the compact form of the filter bars to one calendar', () => {
    expect(fieldText('2026-10-14', 'ad', 'iso')).toBe('2026-10-14');
    expect(fieldText('2026-10-14', 'bs', 'iso')).toMatch(/^20\d\d-\d\d-\d\d$/);
  });
});
