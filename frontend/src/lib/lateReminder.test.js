import { describe, expect, it } from 'vitest';
import { batchText, clockLabel, insertPlaceholder, reminderRule, unknownPlaceholders } from './lateReminder';

describe('late check-in reminder (AT-14)', () => {
  it("fills Rigo's defaults, off until switched on", () => {
    expect(reminderRule({})).toEqual({ enabled: false, at: '10:30', onWeeklyOff: false, onHolidays: false, email: true });
    expect(reminderRule({ lateReminder: { enabled: true, email: false } })).toMatchObject({ enabled: true, at: '10:30', email: false });
  });

  it('shows times the way Rigo does', () => {
    expect(clockLabel('10:30')).toBe('10:30 AM');
    expect(clockLabel('00:05')).toBe('12:05 AM');
    expect(clockLabel('12:00')).toBe('12:00 PM');
    expect(clockLabel('14:05')).toBe('2:05 PM');
    expect(clockLabel('')).toBe('');
  });

  it('says when the batch goes out', () => {
    expect(batchText({ enabled: true, at: '10:30' })).toBe('One batch at 10:30 AM to everyone who checked in late that day.');
    expect(batchText({ enabled: false, at: '10:30' })).toMatch(/^Off/);
    expect(batchText({ enabled: true, at: '' })).toBe('Choose a time.');
  });

  it('inserts a placeholder at the cursor or over the selection', () => {
    expect(insertPlaceholder('Dear ,', 'EmployeeName', 5)).toEqual({ text: 'Dear {EmployeeName},', cursor: 19 });
    expect(insertPlaceholder('Hi there', 'CompanyName', 3, 8)).toEqual({ text: 'Hi {CompanyName}', cursor: 16 });
    expect(insertPlaceholder('x', 'LateMinutes')).toEqual({ text: 'x{LateMinutes}', cursor: 14 });
  });

  it('finds placeholders the template does not offer', () => {
    const allowed = ['EmployeeName', 'LateMinutes'];
    expect(unknownPlaceholders('{EmployeeName} {Salary} {Salary} {Bonus}', allowed)).toEqual(['Bonus', 'Salary']);
    expect(unknownPlaceholders('{EmployeeName} was {LateMinutes} late', allowed)).toEqual([]);
  });
});
