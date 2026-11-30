import { describe, expect, it } from 'vitest';
import { dayNames, parseWeeklyOffCsv } from './weeklyOffCsv';

describe('dayNames', () => {
  it('names the weekdays in the order given', () => {
    expect(dayNames([6, 3])).toBe('Saturday, Wednesday');
    expect(dayNames([])).toBe('None');
  });
});

describe('parseWeeklyOffCsv', () => {
  it('reads the download as it is written, quoted cells and extra columns included', () => {
    const csv =
      '﻿EID,Employee name,Branch,Department,Effective from,Weekly off days,Note\r\n' +
      'E001,Sita Rai,Head office,,2026-12-01,"Wednesday, Saturday",moved\r\n' +
      'E002,Ram,Head office,,2026-12-15,Sunday,\r\n';
    expect(parseWeeklyOffCsv(csv)).toEqual([
      { empCode: 'E001', effectiveFrom: '2026-12-01', days: 'Wednesday, Saturday', note: 'moved' },
      { empCode: 'E002', effectiveFrom: '2026-12-15', days: 'Sunday', note: '' },
    ]);
  });

  it('finds columns by name in any order and understands doubled quotes', () => {
    const csv = 'Weekly off days,EID,Effective from,Note\n"Sat","E9","2026-01-01","say ""hi"""\n';
    expect(parseWeeklyOffCsv(csv)).toEqual([{ days: 'Sat', empCode: 'E9', effectiveFrom: '2026-01-01', note: 'say "hi"' }]);
  });

  it('gives nothing for a file without rows', () => {
    expect(parseWeeklyOffCsv('')).toEqual([]);
    expect(parseWeeklyOffCsv('EID,Effective from\n')).toEqual([]);
  });
});
