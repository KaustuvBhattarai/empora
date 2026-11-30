import { describe, expect, it } from 'vitest';
import { arrangementText, hm, limitsText, planText, settlementPlan, usageNote } from './remoteFlexi';

describe('remote categories', () => {
  it('describes the arrangement and limits', () => {
    expect(arrangementText({ arrangement: 'remote', default_days: [] })).toBe('Remote every working day');
    expect(arrangementText({ arrangement: 'hybrid', default_days: [2, 4] })).toBe('Hybrid: Tue, Thu from home');
    expect(limitsText({ weekly_limit: 2, monthly_limit: null })).toBe('2 a week');
    expect(limitsText({})).toBe('No limit');
  });

  it('tells the person what a request uses and when it goes over', () => {
    const category = { name: 'Hybrid', weeklyLimit: 1, monthlyLimit: 4 };
    expect(usageNote({ category, defaultDay: true })).toMatch(/No request is needed/);
    expect(usageNote({ category, defaultDay: false, used: { week: 0, month: 1 } })).toBe('Hybrid: 0 of 1 this week, 1 of 4 this month.');
    expect(usageNote({ category, defaultDay: false, used: { week: 1, month: 1 } })).toMatch(/goes over the limit/);
    expect(usageNote({ category: null })).toBeNull();
  });
});

describe('flexi settlement', () => {
  const row = (balance, ot = true) => ({ balance_min: balance, daily_target_min: 480, ot_eligible: ot });

  it('deducts whole half days of leave and carries the rest', () => {
    expect(settlementPlan(row(-1200), 'leave', 'ot')).toEqual({ action: 'leave', leaveDays: 2.5, otMin: 0, carriedOut: 0 });
    expect(settlementPlan(row(-300), 'leave', 'ot')).toEqual({ action: 'leave', leaveDays: 0.5, otMin: 0, carriedOut: -60 });
    expect(settlementPlan(row(-100), 'leave', 'ot').action).toBe('carry');
  });

  it('raises overtime only for people paid overtime', () => {
    expect(settlementPlan(row(300), 'leave', 'ot')).toEqual({ action: 'ot', leaveDays: 0, otMin: 300, carriedOut: 0 });
    expect(settlementPlan(row(300, false), 'leave', 'ot')).toEqual({ action: 'carry', leaveDays: 0, otMin: 0, carriedOut: 300 });
    expect(settlementPlan(row(0), 'carry', 'carry').action).toBe('none');
  });

  it('words the plan', () => {
    expect(planText({ action: 'leave', leaveDays: 0.5, carriedOut: -60 })).toBe('Deduct 0.5 days of leave, carry −1 h');
    expect(planText({ action: 'ot', otMin: 300 })).toBe('Overtime 5 h');
    expect(hm(-1200, true)).toBe('−20 h');
    expect(hm(90, true)).toBe('+1 h 30 m');
  });
});
