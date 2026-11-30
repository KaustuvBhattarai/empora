import { describe, expect, it } from 'vitest';
import { breakTimesPaired, cutoffInsideShift, kindForHours, middleOfShift, shiftSavedMessage } from './shiftHours';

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

describe('kindForHours', () => {
  it('follows the hours for Regular and Overnight', () => {
    expect(kindForHours('09:30', '17:30', 'regular')).toBe('regular');
    expect(kindForHours('22:00', '06:00', 'regular')).toBe('overnight');
    expect(kindForHours('09:00', '17:00', 'overnight')).toBe('regular');
  });
  it('keeps Flexi and the current type while the times are incomplete', () => {
    expect(kindForHours('22:00', '06:00', 'flexi')).toBe('flexi');
    expect(kindForHours('9:', '17:00', 'overnight')).toBe('overnight');
  });
});

describe('shiftSavedMessage', () => {
  const label = (d) => `BS(${d})`;
  it('says from when dated hours apply and what is recalculated', () => {
    expect(shiftSavedMessage({ version: { from: '2026-09-15' }, recalculated: 12, locked: 2 }, label)).toBe(
      'Shift saved. The new hours apply from BS(2026-09-15). 12 day(s) are being recalculated. 2 day(s) locked by payroll were left as they are.',
    );
    expect(shiftSavedMessage({ version: { from: '2026-12-01' }, recalculated: 0, locked: 0 }, label)).toBe(
      'Shift saved. The new hours apply from BS(2026-12-01).',
    );
  });
  it('is plain when only the name or type changed', () => {
    expect(shiftSavedMessage({ ok: true, version: null }, label)).toBe('Shift saved.');
    expect(shiftSavedMessage(undefined, label)).toBe('Shift saved.');
  });
});

describe('breakTimesPaired', () => {
  it('needs both break times or neither', () => {
    expect(breakTimesPaired('', '')).toBe(true);
    expect(breakTimesPaired('13:00', '13:30')).toBe(true);
    expect(breakTimesPaired('13:00', '')).toBe(false);
  });
});
