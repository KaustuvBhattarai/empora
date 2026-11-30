import { describe, expect, it } from 'vitest';
import {
  changeText,
  defaultOptions,
  groupKinds,
  fileProblem,
  importAction,
  jobStatus,
  missingChoice,
  nextStepText,
  rowFilters,
  rowStatus,
  stepOf,
  templateFilename,
  templateQuery,
  uploadOptions,
} from './dataImport';

const job = (over) => ({ status: 'verified', ok: 10, issues: 2, unchanged: 0, total: 12, partial: true, canApply: true, ...over });

describe('data import', () => {
  it('names statuses as a dot and a word', () => {
    expect(jobStatus('submitted')).toEqual({ tone: 'warning', label: 'Waiting for approval' });
    expect(rowStatus('issue')).toEqual({ tone: 'danger', label: 'Issue' });
    expect(rowStatus('unchanged').label).toBe('No change');
    expect(jobStatus('odd').label).toBe('odd');
  });

  it('follows the three steps', () => {
    expect(stepOf(null)).toBe(0);
    expect(stepOf(job())).toBe(1);
    expect(stepOf(job({ status: 'imported' }))).toBe(2);
  });

  it('sends only what each kind reads', () => {
    expect(uploadOptions('basic', defaultOptions('basic'))).toEqual({ dateSystem: 'ad', employees: 'active' });
    expect(uploadOptions('accounts', { anything: 1 })).toEqual({});
    expect(uploadOptions('family', { dateSystem: 'bs', x: 1 })).toEqual({ dateSystem: 'bs' });
    expect(defaultOptions('status_history')).toEqual({ dateSystem: 'ad' });
    expect(uploadOptions('department', defaultOptions('department'))).toEqual({});
    const pay = { ...defaultOptions('pay'), heads: ['BASIC', 'DA'], reason: '  Annual increment ', branchId: 'b1', level: ' Officer ' };
    expect(uploadOptions('pay', pay)).toEqual({ dateSystem: 'ad', heads: ['BASIC', 'DA'], reason: 'Annual increment' });
    expect(templateQuery('pay', pay)).toEqual({ dateSystem: 'ad', heads: 'BASIC,DA', branchId: 'b1', level: 'Officer' });
    const sel = { ...defaultOptions('selective'), fields: ['phone', 'email'] };
    expect(templateQuery('selective', sel)).toEqual({ category: 'personal', fields: 'phone,email', dateSystem: 'ad' });
    expect(missingChoice('selective', defaultOptions('selective'))).toMatch(/Choose the fields/);
    expect(missingChoice('selective', sel)).toBeNull();
    expect(templateFilename('pay')).toBe('pay-information.xlsx');
    expect(templateFilename('transfer_history')).toBe('transfer-history.xlsx');
  });

  it('checks the file before sending it', () => {
    expect(fileProblem({ name: 'people.xls', size: 10 })).toMatch(/old Excel file/);
    expect(fileProblem({ name: 'people.pdf', size: 10 })).toMatch(/\.xlsx or CSV/);
    expect(fileProblem({ name: 'people.xlsx', size: 6 * 1024 * 1024 })).toMatch(/larger than 5 MB/);
    expect(fileProblem({ name: 'people.csv', size: 0 })).toBe('The file is empty.');
    expect(fileProblem({ name: 'People.XLSX', size: 10 })).toBeNull();
  });

  it('offers the right import action', () => {
    expect(importAction(job())).toEqual({ label: 'Import 10 valid rows', approve: false });
    expect(importAction(job({ issues: 0 }))).toEqual({ label: 'Import 10 rows', approve: false });
    expect(importAction(job({ partial: false }))).toBeNull(); // all rows or none
    expect(importAction(job({ ok: 0 }))).toBeNull();
    expect(importAction(job({ status: 'submitted', ok: 1 }))).toEqual({ label: 'Approve and import 1 row', approve: true });
    expect(importAction(job({ status: 'submitted', canApply: false }))).toBeNull();
  });

  it('says what happens next', () => {
    expect(nextStepText(job())).toMatch(/Rows with an issue are left out/);
    expect(nextStepText(job({ partial: false }))).toMatch(/Every row must be correct/);
    expect(nextStepText(job({ ok: 0, issues: 0, unchanged: 3 }))).toMatch(/nothing to import/);
    expect(nextStepText(job({ status: 'submitted', mine: true }))).toMatch(/Sent for approval/);
    expect(nextStepText(job({ status: 'imported', applied: 1 }))).toBe('1 row was imported.');
  });

  it('filters rows by Total, OK and Issues', () => {
    expect(rowFilters(job()).map((f) => f.label)).toEqual(['Total 12', 'OK 10', 'Issues 2']);
    expect(rowFilters(job({ unchanged: 3 })).map((f) => f.value)).toContain('unchanged');
    expect(rowFilters(job({ status: 'imported', applied: 9 }))[1].label).toBe('OK 9');
  });

  it('writes a change as a line', () => {
    expect(changeText({ label: 'Bank account', from: '•••• 0123', to: '•••• 4433' })).toBe('Bank account: •••• 0123 → •••• 4433');
    expect(changeText({ label: 'PAN', from: null, to: '•••• 6789' })).toBe('PAN: blank → •••• 6789');
  });

  it('puts the cards under Employees, History and Structure, in that order', () => {
    const kinds = [
      { key: 'branch', group: 'Structure' },
      { key: 'basic', group: 'Employees' },
      { key: 'family', group: 'History' },
      { key: 'pay' },
    ];
    expect(groupKinds(kinds).map((g) => [g.group, g.kinds.map((k) => k.key)])).toEqual([
      ['Employees', ['basic', 'pay']],
      ['History', ['family']],
      ['Structure', ['branch']],
    ]);
    expect(groupKinds([{ key: 'pay', group: 'Employees' }]).map((g) => g.group)).toEqual(['Employees']);
  });
});
