import { describe, expect, it } from 'vitest';
import { BLANK, BACKGROUND_SECTIONS, educationGrade, languageText, passedText, recordLine, skillText } from './backgroundRecords';

describe('background records', () => {
  it('has a blank form for every section', () => {
    for (const s of BACKGROUND_SECTIONS) expect(BLANK[s]).toBeTruthy();
  });

  it('words each kind of record', () => {
    expect(recordLine('references', { name: 'Hari KC', jobTitle: 'Manager', organisation: 'NIC Asia', phone: '9800000000' })).toEqual({
      title: 'Hari KC, Manager',
      detail: 'NIC Asia · 9800000000',
    });
    expect(
      recordLine(
        'seminars',
        { organiser: 'FNCCI', place: 'Kathmandu', country: 'Nepal', fromDate: '2025-01-01', duration: 2, durationUnit: 'day' },
        (d) => `BS(${d})`,
      ),
    ).toEqual({ title: 'FNCCI', detail: 'Kathmandu, Nepal · BS(2025-01-01) · 2 days' });
    expect(recordLine('publications', { type: 'research_paper', name: 'Wheat yields', year: 2024 }).detail).toBe('Research paper · 2024');
    expect(recordLine('activities', { name: 'Football', level: 'advanced' })).toEqual({ title: 'Football', detail: 'Advanced' });
    expect(recordLine('awards', { name: 'Best employee', givenBy: 'HKU', month: 6, year: 2024, cashPrize: 25000 }).detail).toBe(
      'HKU · June 2024 · Cash prize Rs 25,000',
    );
  });

  it('words skills, languages and grades, and takes the old plain names', () => {
    expect(skillText({ name: 'Communication', level: 'expert' })).toBe('Communication (Expert)');
    expect(skillText('Excel')).toBe('Excel');
    expect(languageText({ language: 'Nepali', motherTongue: true, speaking: 'fluent', writing: 'very_good' })).toBe(
      'Nepali (mother tongue) · speaks Fluent · writes Very good',
    );
    expect(languageText('English')).toBe('English');
    expect(educationGrade({ result: '72', gradeType: 'percent' })).toBe('72%');
    expect(educationGrade({ result: '3.6', gradeType: 'gpa' })).toBe('GPA 3.6');
    expect(educationGrade({ result: 'First division' })).toBe('First division');
    expect(passedText({ endYear: 2015, passedMonth: 6 })).toBe('Passed June 2015');
    expect(passedText({})).toBe(null);
  });
});
