import { describe, expect, it } from 'vitest';
import { codeFor, itemBody, listOptions, unlistedText } from './managedLists';

describe('managed lists', () => {
  it('makes a code from the name when it fits', () => {
    expect(codeFor('  Jr.  Officer ')).toBe('Jr. Officer');
    expect(codeFor('Assistant Manager Grade Two')).toBe('Assistant Manager Gr');
  });

  it('sends only the fields of the list', () => {
    expect(itemBody('levels', { code: ' L1 ', nameEn: 'Officer', rank: '3', branchId: 'b' })).toEqual({
      code: 'L1',
      nameEn: 'Officer',
      rank: 3,
    });
    expect(itemBody('levels', { code: 'L1', nameEn: 'Officer', rank: '' }).rank).toBeNull();
    expect(itemBody('locations', { id: 'x', code: 'BRJ', nameEn: 'Birgunj', branchId: '', active: false })).toEqual({
      code: 'BRJ',
      nameEn: 'Birgunj',
      branchId: null,
      active: false,
    });
  });

  it('sends a level’s job type only when the form has it, blank as null', () => {
    expect(itemBody('levels', { code: 'ML', nameEn: 'Mid Level', rank: 20, jobType: 'clerical' }).jobType).toBe('clerical');
    expect(itemBody('levels', { code: 'ML', nameEn: 'Mid Level', rank: 20, jobType: null }).jobType).toBeNull();
    expect('jobType' in itemBody('levels', { code: 'ML', nameEn: 'Mid Level' })).toBe(false);
    expect('jobType' in itemBody('locations', { code: 'X', nameEn: 'X', jobType: 'clerical' })).toBe(false);
  });

  it('names the people whose text is not in the list', () => {
    expect(unlistedText('levels', [{ text: 'Officer', count: 1 }])).toBe(
      '1 person has a level not in this list. Add it to link those people, or correct their records.',
    );
    expect(
      unlistedText('locations', [
        { text: 'A', count: 2 },
        { text: 'B', count: 1 },
      ]),
    ).toMatch(/^3 people have a location/);
  });

  it('lists levels by rank and keeps a person’s own text', () => {
    const items = [
      { name_en: 'Officer', rank: 5, active: true },
      { name_en: 'Director', rank: 1, active: true },
      { name_en: 'Old', rank: 2, active: false },
      { name_en: 'Helper', rank: null, active: true },
    ];
    expect(listOptions(items, null).map((o) => o.value)).toEqual(['Director', 'Officer', 'Helper']);
    expect(listOptions(items, 'Old').map((o) => o.value)).toEqual(['Director', 'Old', 'Officer', 'Helper']);
    expect(listOptions(items, 'Trainee')[0]).toEqual({ value: 'Trainee', label: 'Trainee (not in the list)' });
    expect(listOptions(items, 'officer').length).toBe(3);
  });
});
