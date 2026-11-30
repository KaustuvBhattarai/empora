import { describe, expect, it } from 'vitest';
import { createBody, editBody, joinPhone, missingOnCreate, offDays, splitPhone, toForm, unitsForBranch } from './employeeForm';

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

describe('Add Employee as Rigo has it (CH-2)', () => {
  it('asks for gender and date of birth, saying why', () => {
    expect(missingOnCreate({ gender: 'female', dob: '1994-04-14' })).toEqual({});
    const missing = missingOnCreate({ gender: null, dob: '' });
    expect(missing.gender).toMatch(/tax rebate/);
    expect(missing.dob).toMatch(/retirement date/);
  });

  it('sends the photo as its stored file, and the parents, job status and appointment only when added', () => {
    const body = createBody({ empCode: 'A1', photo: { id: 'f1', filename: 'me.png' }, fatherName: 'Hari', workerCategoryId: 'c1' });
    expect(body).toEqual({ empCode: 'A1', photoFileId: 'f1', fatherName: 'Hari', workerCategoryId: 'c1' });
    expect(createBody({ empCode: 'A1', photo: null })).toEqual({ empCode: 'A1' });
    const base = toForm({ ...row, worker_category_id: 'c1', hiring_method: 'referral', cit_amount: '1500.00' });
    expect(base).toMatchObject({ workerCategoryId: 'c1', hiringMethod: 'referral', citAmount: '1500.00', contractEnd: null });
    const draft = {
      ...base,
      workerCategoryId: 'c2',
      fatherName: 'Hari',
      photo: { id: 'f2' },
      hiringMethod: 'direct_hire',
      contractEnd: '2027-07-16',
    };
    expect(editBody(base, draft)).toEqual({ hiringMethod: 'direct_hire', contractEnd: '2027-07-16' });
  });

  it('keeps a phone number with its country code, Nepal by default', () => {
    expect(splitPhone('+977 9841000001')).toEqual({ code: '+977', number: '9841000001' });
    expect(splitPhone('+919810000000')).toEqual({ code: '+91', number: '9810000000' });
    expect(splitPhone('9841000001')).toEqual({ code: '+977', number: '9841000001' });
    expect(joinPhone('+977', ' 9841000001 ')).toBe('+977 9841000001');
    expect(joinPhone('+91', '')).toBe('');
    expect(joinPhone('+977', '+44 2070000000')).toBe('+44 2070000000');
  });

  it("narrows Department to the branch's units and those under no branch", () => {
    const units = [
      { value: 'u1', branchId: 'b1' },
      { value: 'u2', branchId: 'b2' },
      { value: 'u3', branchId: null },
    ];
    expect(unitsForBranch(units, 'b1').map((u) => u.value)).toEqual(['u1', 'u3']);
    expect(unitsForBranch(units, null)).toHaveLength(3);
  });
});
