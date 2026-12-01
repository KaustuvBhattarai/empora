import { describe, expect, it } from 'vitest';
import { cleanBox, dateCalendar, dateLabel, fieldName, newBox, parseDateLabel } from './fields';

const at = { page: 0, x: 0.1, y: 0.1, w: 0.2, h: 0.03 };

describe('cleanBox calendar', () => {
  it('keeps the calendar of a date field', () => {
    expect(cleanBox({ ...at, kind: 'date', calendar: 'bs' }).calendar).toBe('bs');
    expect(cleanBox({ ...at, kind: 'date', calendar: 'ad' }).calendar).toBe('ad');
  });

  it('sends AD for a date field without one', () => {
    expect(cleanBox({ ...at, kind: 'date' }).calendar).toBe('ad');
  });

  it('never sends a calendar for other kinds', () => {
    for (const kind of ['signature', 'initials', 'name', 'email', 'text', 'number', 'checkbox', 'select']) {
      expect(cleanBox({ ...at, kind, calendar: 'bs', label: 'X', options: ['a', 'b'] })).not.toHaveProperty('calendar');
    }
  });

  it('starts a new date field in AD', () => {
    expect(newBox('date', 0, 0.5, 0.5).calendar).toBe('ad');
    expect(newBox('text', 0, 0.5, 0.5)).not.toHaveProperty('calendar');
  });
});

describe('date field names', () => {
  it('say the calendar', () => {
    expect(fieldName({ kind: 'date', calendar: 'bs' })).toBe('Date (BS)');
    expect(fieldName({ kind: 'date' })).toBe('Date (AD)');
    expect(dateCalendar({ calendar: 'xx' })).toBe('ad');
  });
});

describe('dateLabel', () => {
  it('formats a fixed day in AD', () => {
    expect(dateLabel('2026-12-01', 'ad')).toBe('1 December 2026');
    expect(dateLabel('2026-01-09T10:00:00Z', 'ad')).toBe('9 January 2026');
  });

  it('formats a fixed day in BS', () => {
    expect(dateLabel('2026-12-01', 'bs')).toBe('15 Mangsir 2083');
    expect(dateLabel('2026-04-14', 'bs')).toBe('1 Baishakh 2083');
  });

  it('is empty for no date', () => {
    expect(dateLabel(null, 'ad')).toBe('');
    expect(dateLabel('', 'bs')).toBe('');
  });

  it('falls back to AD outside the BS calendar table', () => {
    expect(dateLabel('1800-01-01', 'bs')).toBe('1 January 1800');
  });
});

describe('parseDateLabel', () => {
  it('reads a label back to the ISO date', () => {
    expect(parseDateLabel('1 December 2026', 'ad')).toBe('2026-12-01');
    expect(parseDateLabel('15 Mangsir 2083', 'bs')).toBe('2026-12-01');
    expect(parseDateLabel(' 15 mangsir 2083 ', 'bs')).toBe('2026-12-01');
  });

  it('refuses what is not a date in that calendar', () => {
    expect(parseDateLabel('31 February 2026', 'ad')).toBeNull();
    expect(parseDateLabel('15 Mangsir 2083', 'ad')).toBeNull();
    expect(parseDateLabel('1 December 2026', 'bs')).toBeNull();
    expect(parseDateLabel('tomorrow', 'ad')).toBeNull();
    expect(parseDateLabel(undefined, 'bs')).toBeNull();
  });
});
