import { describe, expect, it } from 'vitest';
import { createBody, editBody, offDays, toForm } from './employeeForm';

const row = {
  emp_code: 'E001',
  name_en: 'Sita Sharma',
  name_ne: null,
  gender: 'female',
  phone: '9800000000',
  email: 'sita@example.com',
  designation: 'Accountant',
  grade: 'G5',
  weekly_off_days: [6],
  ot_eligible: true,
  regime: 'ssf',
  is_resident: true,
  branch_id: 'b1',
  manager_id: 'm1',
  employment_type: 'regular',
  shift_id: 's1',
  exit_date: null,
};

describe('employee form bodies', () => {
  it('sends nothing when nothing changed (no new history rows)', () => {
    const base = toForm(row);
    expect(editBody(base, { ...base })).toEqual({});
    expect(editBody(base, { ...base, weeklyOffDays: offDays([6]) })).toEqual({});
  });

  it('sends only what changed, and an emptied field as null', () => {
    const base = toForm(row);
    expect(editBody(base, { ...base, phone: '', gender: null, nameNe: 'सीता शर्मा', shiftId: null })).toEqual({
      phone: null,
      gender: null,
      nameNe: 'सीता शर्मा',
      shiftId: null,
    });
  });

  it('edits level and group structure like any other field', () => {
    const base = toForm({ ...row, job_level: 'Officer', business_unit: 'HKU', alt_code: 'EHKU005' });
    expect(base).toMatchObject({ jobLevel: 'Officer', businessUnit: 'HKU', altCode: 'EHKU005', workLocation: '', jobLevelSince: null });
    expect(editBody(base, { ...base, jobLevel: 'Manager', jobLevelSince: '2026-07-17', businessUnit: '' })).toEqual({
      jobLevel: 'Manager',
      jobLevelSince: '2026-07-17',
      businessUnit: null,
    });
  });

  it('never sends placement or the exit date on an edit, and secrets only when typed', () => {
    const base = toForm(row);
    const draft = {
      ...base,
      designation: 'Manager',
      branchId: 'b2',
      managerId: null,
      exitDate: '2026-12-01',
      pan: '',
      bankAccount: '12345678',
    };
    expect(editBody(base, draft)).toEqual({ bankAccount: '12345678' });
  });

  it('a new employee sends what was filled in, placement included', () => {
    expect(createBody({ empCode: 'E9', nameEn: 'New', nameNe: '', managerId: 'm1', orgUnitId: null, email: '  ' })).toEqual({
      empCode: 'E9',
      nameEn: 'New',
      managerId: 'm1',
    });
  });

  it('orders weekly off days', () => {
    expect(offDays(['6', '0', 6])).toEqual([0, 6]);
  });
});
