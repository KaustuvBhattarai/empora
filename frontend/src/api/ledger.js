import { del, download, get, patch, post, put, qs } from './client';

/** Loans and advances (PS-10). */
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
};
