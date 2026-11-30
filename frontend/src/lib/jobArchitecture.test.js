import { describe, expect, it } from 'vitest';
import {
  categoryLabel,
  familyBody,
  jobTypeLabel,
  levelChoices,
  levelNames,
  levelOutsideTitle,
  levelsSummary,
  titleLevelNames,
} from './jobArchitecture';

const LEVELS = [
  { id: 's', name_en: 'Senior Level', rank: 10, active: true },
  { id: 'm', name_en: 'Mid Level', rank: 20, active: true },
  { id: 'o', name_en: 'Operator', rank: 15, active: true },
  { id: 'x', name_en: 'Old Level', rank: 5, active: false },
];

describe('job architecture', () => {
  it('names a title’s levels in rank order and shortens long lists', () => {
    expect(levelNames(['m', 's', 'gone'], LEVELS)).toEqual(['Senior Level', 'Mid Level']);
    expect(levelsSummary([], LEVELS)).toBe('Any level');
    expect(levelsSummary(['s'], LEVELS)).toBe('Senior Level');
    expect(levelsSummary(['m', 's', 'o'], LEVELS)).toBe('Senior Level +2 more');
    expect(levelsSummary(['m', 's', 'o'], LEVELS, 2)).toBe('Senior Level, Operator +1 more');
    const eight = Array.from({ length: 8 }, (_, i) => ({ id: `l${i}`, name_en: `Level ${i}`, rank: i, active: true }));
    expect(
      levelsSummary(
        eight.map((l) => l.id),
        eight,
      ),
    ).toBe('Level 0 +7 more');
  });

  it('offers active levels, and a switched-off one only to the title that has it', () => {
    expect(levelChoices(LEVELS, []).map((o) => o.value)).toEqual(['s', 'o', 'm']);
    expect(levelChoices(LEVELS, ['x'])[0]).toEqual({ value: 'x', label: 'Old Level (inactive)' });
  });

  it('finds the levels of a person’s title by its name, and flags a level outside them', () => {
    const titles = [
      { name_en: 'Manager', level_ids: ['m', 's'] },
      { name_en: 'Helper', level_ids: [] },
    ];
    expect(titleLevelNames(titles, LEVELS, ' manager ')).toEqual(['Senior Level', 'Mid Level']);
    expect(titleLevelNames(titles, LEVELS, 'Helper')).toBeNull();
    expect(titleLevelNames(titles, LEVELS, 'Unknown')).toBeNull();
    expect(titleLevelNames(titles, LEVELS, '')).toBeNull();
    const allowed = titleLevelNames(titles, LEVELS, 'Manager');
    expect(levelOutsideTitle(allowed, 'Operator')).toBe(true);
    expect(levelOutsideTitle(allowed, 'mid level')).toBe(false);
    expect(levelOutsideTitle(allowed, null)).toBe(false);
    expect(levelOutsideTitle(null, 'Operator')).toBe(false);
  });

  it('labels Rigo’s types and categories, blank as a dash', () => {
    expect(jobTypeLabel('non_clerical')).toBe('Non-clerical');
    expect(jobTypeLabel(null)).toBe('—');
    expect(categoryLabel('administration')).toBe('Administration');
    expect(categoryLabel(null)).toBe('—');
  });

  it('sends a family with a blank code as null', () => {
    expect(familyBody({ nameEn: ' Finance ', code: ' ' })).toEqual({ nameEn: 'Finance', code: null });
    expect(familyBody({ id: 'f', nameEn: 'Finance', code: 'FIN', active: false })).toEqual({
      nameEn: 'Finance',
      code: 'FIN',
      active: false,
    });
  });
});
