import { describe, expect, it } from 'vitest';
import { flagText, flagToSelect, selectToFlag } from './accountsTax';

describe('Accounts & Tax flags', () => {
  it('keeps a blank flag blank, apart from No', () => {
    expect(flagText('localEmployee', null)).toBe('—');
    expect(flagText('localEmployee', false)).toBe('No');
    expect(flagText('doNotCalculateTax', true)).toBe('Yes');
  });

  it('names enrolment as Rigo does', () => {
    expect(flagText('citEnabled', true)).toBe('Enabled');
    expect(flagText('pfEnabled', false)).toBe('Disabled');
    expect(flagText('ssfEnabled', undefined)).toBe('—');
  });

  it('round-trips the three-way select', () => {
    for (const v of [true, false, null]) expect(selectToFlag(flagToSelect(v))).toBe(v);
  });
});
