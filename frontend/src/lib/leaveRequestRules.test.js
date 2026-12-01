import { describe, expect, it } from 'vitest';
import { daysBetween, reasonRequired, ruleMessage, stillOffered, typeOptions, windowAndMinimum } from './leaveRequestRules';

const AL = { id: 'al', name_en: 'Annual leave', max_days_ahead: 30, max_days_back: 60, min_days: 0, reason_required: true };
const SL = { id: 'sl', name_en: 'Sick leave', max_days_ahead: 90, max_days_back: 90, min_days: '1.5', reason_required: false };
const TODAY = '2026-12-01';

describe('typeOptions', () => {
  it('offers only what the server listed, in its order', () => {
    expect(typeOptions([AL, SL])).toEqual([
      { value: 'al', label: 'Annual leave' },
      { value: 'sl', label: 'Sick leave' },
    ]);
  });
  it('keeps the type being edited even when it is no longer offered', () => {
    expect(typeOptions([AL], SL).map((o) => o.value)).toEqual(['al', 'sl']);
    expect(typeOptions([AL], AL)).toHaveLength(1);
  });
  it('is empty before the list arrives', () => {
    expect(typeOptions(undefined)).toEqual([]);
  });
});

describe('stillOffered', () => {
  it('drops a choice that is no longer on offer', () => {
    expect(stillOffered([AL, SL], 'sl')).toBe('sl');
    expect(stillOffered([AL], 'sl')).toBeNull();
    expect(stillOffered(null, 'sl')).toBeNull();
  });
});

describe('daysBetween', () => {
  it('counts calendar days', () => {
    expect(daysBetween('2026-12-31', '2026-12-01')).toBe(30);
    expect(daysBetween('2026-12-01', '2026-12-31')).toBe(-30);
  });
});

describe('windowAndMinimum', () => {
  it('refuses a start 31 days ahead and accepts 30', () => {
    expect(windowAndMinimum(AL, { from: '2026-12-31', today: TODAY })).toEqual([]);
    const r = windowAndMinimum(AL, { from: '2027-01-01', today: TODAY });
    expect(ruleMessage(r, 'from')).toBe('Annual leave can be requested at most 30 day(s) ahead');
  });
  it('accepts 90 days back and refuses 91 for sick leave', () => {
    expect(windowAndMinimum(SL, { from: '2026-09-02', today: TODAY })).toEqual([]);
    expect(ruleMessage(windowAndMinimum(SL, { from: '2026-09-01', today: TODAY }), 'from')).toBe(
      'Sick leave can be requested at most 90 day(s) back',
    );
  });
  it('checks the minimum for whole days only', () => {
    const base = { from: TODAY, today: TODAY, days: 1 };
    expect(ruleMessage(windowAndMinimum(SL, base), 'days')).toBe('Sick leave needs at least 1.5 day(s) per request');
    expect(windowAndMinimum(SL, { ...base, wholeDay: false })).toEqual([]);
    expect(windowAndMinimum(SL, { ...base, days: 2 })).toEqual([]);
    expect(windowAndMinimum(SL, { ...base, days: null })).toEqual([]);
  });
  it('is skipped when HR assigns', () => {
    expect(windowAndMinimum(AL, { from: '2027-06-01', today: TODAY, assign: true })).toEqual([]);
    expect(windowAndMinimum(SL, { from: TODAY, today: TODAY, days: 1, assign: true })).toEqual([]);
  });
  it('has no limit where the type sets none', () => {
    expect(
      windowAndMinimum({ name_en: 'X', max_days_ahead: null, max_days_back: null, min_days: 0 }, { from: '2030-01-01', today: TODAY }),
    ).toEqual([]);
    expect(windowAndMinimum(null, { from: TODAY, today: TODAY })).toEqual([]);
  });
});

describe('reasonRequired', () => {
  it('follows the type', () => {
    expect(reasonRequired(AL)).toBe(true);
    expect(reasonRequired(SL)).toBe(false);
    expect(reasonRequired(undefined)).toBe(false);
  });
});
