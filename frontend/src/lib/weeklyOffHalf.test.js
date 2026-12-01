import { describe, expect, it } from 'vitest';
import { dayNamesWithHalves, dayState, hasHalfDay, setDayState } from './weeklyOffHalf';

describe('half day weekly off', () => {
  it('reads a weekday as working, off, or a half day', () => {
    expect(dayState([5], { 6: 'first' }, 5)).toBe('off');
    expect(dayState([5], { 6: 'first' }, 6)).toBe('first');
    expect(dayState([5], { 6: 'second' }, 6)).toBe('second');
    expect(dayState([5], {}, 1)).toBe('work');
    expect(dayState(undefined, undefined, 0)).toBe('work');
    expect(dayState([], { 6: 'noon' }, 6)).toBe('work');
  });

  it('moves a weekday between states without ever keeping it in both', () => {
    let r = setDayState([6], {}, 6, 'first');
    expect(r).toEqual({ days: [], halfDays: { 6: 'first' } });
    r = setDayState(r.days, r.halfDays, 6, 'off');
    expect(r).toEqual({ days: [6], halfDays: {} });
    r = setDayState(r.days, r.halfDays, 5, 'second');
    expect(r).toEqual({ days: [6], halfDays: { 5: 'second' } });
    r = setDayState(r.days, r.halfDays, 6, 'work');
    expect(r).toEqual({ days: [], halfDays: { 5: 'second' } });
  });

  it('keeps the full days in weekday order', () => {
    expect(setDayState([6, 1], {}, 3, 'off').days).toEqual([1, 3, 6]);
  });

  it('writes the days off in words', () => {
    expect(dayNamesWithHalves([5], { 6: 'first' })).toBe('Friday, Saturday (first half)');
    expect(dayNamesWithHalves([], { 6: 'second', 3: 'first' })).toBe('Wednesday (first half), Saturday (second half)');
    expect(dayNamesWithHalves([], {})).toBe('None');
    expect(dayNamesWithHalves(null, null)).toBe('None');
  });

  it('tells whether a rule has a half day', () => {
    expect(hasHalfDay({ 6: 'first' })).toBe(true);
    expect(hasHalfDay({})).toBe(false);
    expect(hasHalfDay(undefined)).toBe(false);
  });
});
