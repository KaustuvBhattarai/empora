import { describe, expect, it } from 'vitest';
import {
  addressText,
  ageOn,
  cleanAddress,
  districtOptions,
  ETHNICITIES,
  EMERGENCY_RELATIONS,
  localBodyOptions,
  matchOption,
  provinceOf,
  suggestedTax,
  wardsOf,
  withCurrent,
} from './personalInfo';

const DIVS = {
  provinces: [
    {
      name: 'Madhesh',
      districts: [
        {
          name: 'Parsa',
          localBodies: [
            { name: 'Birgunj Metropolitan City', wards: 32 },
            { name: 'Thori Rural Municipality', wards: 5 },
          ],
        },
        { name: 'Bara', localBodies: [{ name: 'Kalaiya Sub-Metropolitan City', wards: 27 }] },
      ],
    },
    { name: 'Bagmati', districts: [{ name: 'Kathmandu', localBodies: [{ name: 'Kirtipur Municipality', wards: 10 }] }] },
  ],
};

describe('personal information', () => {
  it('suggests the tax status from the marital status', () => {
    expect(suggestedTax('married')).toBe('couple');
    expect(['single', 'divorced', 'widow', 'widower'].map(suggestedTax)).toEqual(['single', 'single', 'single', 'single']);
    expect(suggestedTax(null)).toBeNull();
  });

  it('counts whole years of age', () => {
    expect(ageOn('1990-06-15', '2026-06-14')).toBe(35);
    expect(ageOn('1990-06-15', '2026-06-15')).toBe(36);
    expect(ageOn(null, '2026-06-15')).toBeNull();
  });

  it('keeps a value the list does not have', () => {
    expect(withCurrent(['Father', 'Mother'], 'Uncle')[0]).toEqual({ value: 'Uncle', label: 'Uncle' });
    expect(withCurrent(['Father', 'Mother'], 'father')).toHaveLength(2);
    expect(matchOption(EMERGENCY_RELATIONS, 'father-in-law')).toBe('Father-in-Law');
    expect(matchOption(EMERGENCY_RELATIONS, 'Uncle')).toBe('Uncle');
    expect(EMERGENCY_RELATIONS).toHaveLength(13);
    expect(ETHNICITIES).toContain('Newa (Newar)');
  });

  it('narrows districts and local bodies', () => {
    expect(districtOptions(DIVS, 'Madhesh')).toEqual(['Bara', 'Parsa']);
    expect(districtOptions(DIVS, null)).toEqual(['Bara', 'Kathmandu', 'Parsa']);
    expect(provinceOf(DIVS, ' parsa ')).toBe('Madhesh');
    expect(localBodyOptions(DIVS, 'Parsa')).toEqual(['Birgunj Metropolitan City', 'Thori Rural Municipality']);
    expect(wardsOf(DIVS, 'Parsa', 'Birgunj')).toBe(32);
    expect(wardsOf(DIVS, 'Parsa', 'Somewhere')).toBeNull();
  });

  it('writes an address on one line', () => {
    expect(
      addressText({ street: 'Ghantaghar', ward: 12, municipality: 'Birgunj Metropolitan City', district: 'Parsa', province: 'Madhesh' }),
    ).toBe('Ghantaghar, Ward 12, Birgunj Metropolitan City, Parsa, Madhesh Province');
    expect(addressText({ street: 'Main Road', country: 'India' })).toBe('Main Road, India');
    expect(addressText({ street: 'Main Road', country: 'Nepal' })).toBe('Main Road');
    expect(addressText(null)).toBe('—');
    expect(cleanAddress({ province: '', ward: null, district: 'Parsa' })).toEqual({ district: 'Parsa' });
    expect(cleanAddress({ province: '' })).toBeNull();
  });
});
