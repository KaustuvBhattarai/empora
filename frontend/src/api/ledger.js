import { del, download, get, patch, post, put, qs } from './client';

/** Loans and advances (PS-10) and the payroll voucher setting, voucher and salary journal (PS-11, PR-5). */
export const ledger = {
  schemes: () => get('/payroll/loan-schemes'),
  createScheme: (b) => post('/payroll/loan-schemes', b),
  updateScheme: (id, b) => patch(`/payroll/loan-schemes/${id}`, b),
  /** `q`: { employeeId, schemeKind, status: running | history | all }. */
  loans: (q) => get('/payroll/loans', q),
  createLoan: (b) => post('/payroll/loans', b),
  updateLoan: (id, b) => patch(`/payroll/loans/${id}`, b),
  previewLoan: (b) => post('/payroll/loans/preview', b),
  loanSchedule: (id) => get(`/payroll/loans/${id}/schedule`),
  importLoans: (csv, dryRun) => post(`/payroll/loans/import${dryRun ? '?dryRun=1' : ''}`, { csv }),

  accounts: () => get('/payroll/gl-accounts'),
  createAccount: (b) => post('/payroll/gl-accounts', b),
  updateAccount: (id, b) => patch(`/payroll/gl-accounts/${id}`, b),
  deleteAccount: (id) => del(`/payroll/gl-accounts/${id}`),
  applyRigoSetting: () => post('/payroll/gl-accounts/rigo'),
  mappings: () => get('/payroll/gl-mappings'),
  saveMappings: (mappings) => put('/payroll/gl-mappings', { mappings }),
  ledgerCodes: (q) => get('/payroll/employee-ledger-codes', q),
  saveLedgerCode: (b) => put('/payroll/employee-ledger-codes', b),
  importLedgerCodes: (csv) => post('/payroll/employee-ledger-codes/import', { csv }),

  /** `q`: { runId } or { bsYear, bsMonth }, plus branchId, orgUnitId, employeeId, population. */
  journal: (q) => get('/payroll/reports/journal', q),
  journalCsv: (q, filename) => download(`/payroll/reports/journal${qs({ ...q, format: 'csv' })}`, filename),
  runVoucherCsv: (runId, filename) => download(`/payroll/runs/${runId}/voucher${qs({ format: 'csv', population: 'all' })}`, filename),
};
