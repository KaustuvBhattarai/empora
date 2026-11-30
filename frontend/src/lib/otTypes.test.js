import { describe, expect, it } from 'vitest';
import {
  autoRulesBody,
  autoRulesForm,
  codeFromName,
  constraintText,
  eligibilityText,
  initiatedBy,
  otFilters,
  rateText,
  resultSummary,
  timeRange,
  timeSpan,
  typeBody,
  typeForm,
  typeOption,
  typeValid,
} from './otTypes';

describe('overtime types, times and assign (AT-17)', () => {
  it('counts the minutes from the start to the end, past midnight too', () => {
    expect(timeSpan('18:00', '20:00')).toBe(120);
    expect(timeSpan('22:30', '00:30')).toBe(120);
    expect(timeSpan('18:00', '18:00')).toBe(0);
    expect(timeSpan('', '20:00')).toBe(0);
    expect(timeSpan(null, undefined)).toBe(0);
  });
  it('shows times, the type and who started it', () => {
    expect(timeRange('18:00:00', '20:00:00')).toBe('18:00 to 20:00');
    expect(timeRange(null, null)).toBe('');
    expect(initiatedBy({ assigned: true })).toBe('Admin');
    expect(initiatedBy({ assigned: false })).toBe('Request');
    expect(typeOption({ id: 'a', name: 'Festival Overtime', multiplier: 2 })).toEqual({ value: 'a', label: 'Festival Overtime (200%)' });
    expect(typeOption({ id: 'b', name: 'Casual worker', rateMethod: 'fixed', fixedRate: 150 }).label).toBe(
      'Casual worker (Rs 150 per hour)',
    );
  });
  it('sends only the filters set', () => {
    expect(otFilters({ type: 't', employee: '', branch: 'b', unit: null })).toEqual({ otTypeId: 't', branchId: 'b' });
    expect(otFilters({})).toEqual({});
  });
  it('summarises per-person results', () => {
    const r = resultSummary(
      [
        { employeeId: '1', id: 'x' },
        { employeeId: '2', error: 'not eligible' },
      ],
      (id) => (id === '2' ? 'Ram' : 'Sita'),
    );
    expect(r).toEqual({ done: 1, refused: ['Ram: not eligible'] });
  });
  it('makes the code as the server does', () => {
    expect(codeFromName('Festival Overtime')).toBe('FESTIVAL_OVERTIME');
    expect(codeFromName('2nd shift')).toBe('OT_2ND_SHIFT');
    expect(codeFromName('  ')).toBe('');
  });
});

describe('the rest of the type form and the automatic rules (PS-18)', () => {
  it("shows Rigo's Calculation, Constraints and Eligibility", () => {
    expect(rateText({ multiplier: 1.5 })).toBe('150% of the hourly wage');
    expect(rateText({ rateMethod: 'fixed', fixedRate: 1500 })).toBe('Rs 1,500 per hour');
    expect(constraintText({ minDayMin: 60, maxDayMin: 180, excludeAfterMin: 30, allowOnLeave: false })).toBe(
      '60 to 180 min a day · 30 min after office end not counted · not on leave days',
    );
    expect(constraintText({ minDayMin: null, maxDayMin: 120, allowOnLeave: true })).toBe('at most 120 min a day');
    expect(constraintText({ allowOnLeave: true })).toBe('');
    expect(eligibilityText({ eligibleLevels: ['Worker'], eligibleDesignationIds: [], eligibleCategoryIds: ['a', 'b'] })).toBe(
      '1 level, 2 categories',
    );
    expect(eligibilityText({})).toBe('Everyone');
  });
  it('turns the form into the body: the percentage as a multiplier, empty minutes as none', () => {
    const v = { ...typeForm(null), name: 'Festival Overtime', componentCode: 'OT', percent: 200, maxDayMin: 240 };
    expect(typeValid(v)).toBe(true);
    expect(typeBody(v)).toMatchObject({
      code: 'FESTIVAL_OVERTIME',
      rateMethod: 'multiplier',
      multiplier: 2,
      fixedRate: null,
      minDayMin: null,
      maxDayMin: 240,
      allowOnLeave: true,
    });
    const f = { ...v, rateMethod: 'fixed', fixedRate: '150' };
    expect(typeBody(f)).toMatchObject({ multiplier: null, fixedRate: 150 });
    expect(typeValid({ ...v, percent: 120 })).toBe(false);
    expect(typeValid({ ...f, fixedRate: '' })).toBe(false);
    expect(typeValid({ ...v, minDayMin: 90, maxDayMin: 60 })).toBe(false);
    expect(typeForm({ id: 'x', name: 'S', code: 'S', multiplier: 1.5, componentCode: 'OT' })).toMatchObject({
      percent: 150,
      rateMethod: 'multiplier',
      minDayMin: '',
      eligibleLevels: [],
    });
  });
  it('keeps one rule per kind of day, a kind with no type having none', () => {
    const form = autoRulesForm([{ dayKind: 'festival', otTypeId: 't', afterHours: 0 }]);
    expect(form.regular).toEqual({ otTypeId: null, afterHours: 8 });
    expect(form.festival).toEqual({ otTypeId: 't', afterHours: 0 });
    expect(autoRulesBody(true, { ...form, regular: { otTypeId: 'c', afterHours: '9' } })).toEqual({
      automaticOvertime: true,
      rules: [
        { dayKind: 'regular', otTypeId: 'c', afterHours: 9 },
        { dayKind: 'festival', otTypeId: 't', afterHours: 0 },
      ],
    });
  });
});
