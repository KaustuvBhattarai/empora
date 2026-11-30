import { describe, expect, it } from 'vitest';
import { cutoffInsideShift, middleOfShift } from './shiftHours';

describe('middleOfShift', () => {
  it('splits a day shift in the middle', () => {
    expect(middleOfShift('09:30', '17:30')).toBe('13:30');
    expect(middleOfShift('09:30', '18:00')).toBe('13:45');
    expect(middleOfShift('10:00', '17:31')).toBe('13:45');
  });
  it('splits a night shift after midnight', () => {
    expect(middleOfShift('22:00', '06:00')).toBe('02:00');
    expect(middleOfShift('18:00', '06:00')).toBe('00:00');
  });
  it('gives null for times that are not HH:MM', () => {
    expect(middleOfShift('9:30', '17:30')).toBeNull();
    expect(middleOfShift('', '17:30')).toBeNull();
  });
});

describe('cutoffInsideShift', () => {
  it('accepts a cut-off inside the shift and an empty one', () => {
    expect(cutoffInsideShift('09:30', '17:30', '13:00')).toBe(true);
    expect(cutoffInsideShift('09:30', '17:30', '')).toBe(true);
    expect(cutoffInsideShift('22:00', '06:00', '02:00')).toBe(true);
  });
  it('refuses the shift ends and times outside it', () => {
    expect(cutoffInsideShift('09:30', '17:30', '09:30')).toBe(false);
    expect(cutoffInsideShift('09:30', '17:30', '17:30')).toBe(false);
    expect(cutoffInsideShift('09:30', '17:30', '19:00')).toBe(false);
    expect(cutoffInsideShift('22:00', '06:00', '12:00')).toBe(false);
  });
});
