import { download, get, patch, post, put, qs } from './client';

/** Pay on the employee record (PS-8) and standing stops of pay (PP-5). */
export const pay = {
  employee: (id) => get(`/payroll/employees/${id}/pay`),
  /** `b`: { code, amount, from, reasonCode, note, untilBsYear, untilBsMonth }. */
  revise: (id, b) => post(`/payroll/employees/${id}/pay/revise`, b),
  /** `b`: { codes, fromBsYear, fromBsMonth }. */
  assign: (id, b) => post(`/payroll/employees/${id}/pay/assign`, b),
  // Rigo's "Assign this income to similar other employees, too" (PS-9): the choices, then Check (dryRun) or save.
  similarOptions: () => get('/payroll/pay/assign-bulk'),
  assignBulk: (b) => post('/payroll/pay/assign-bulk', b),
  /** `b`: { code, fromBsYear, fromBsMonth, reasonCode, note }. */
  disable: (id, b) => post(`/payroll/employees/${id}/pay/disable`, b),
  remove: (id, code) => post(`/payroll/employees/${id}/pay/remove`, { code }),
  history: (id, code) => get(`/payroll/employees/${id}/pay/history`, { code }),

  /** `q`: { tab: stopped | history | cancelled, employeeId }. */
  overview: () => get('/payroll/overview'),
  // Rigo's Salary Advance Rule and the employee's advance requests (PS-19); Reset Income Rule (PS-26).
  advanceRule: () => get('/payroll/advance-rule'),
  saveAdvanceRule: (b) => put('/payroll/advance-rule', b),
  myAdvances: () => get('/me/advance-requests'),
  requestAdvance: (b) => post('/me/advance-requests', b),
  cancelAdvance: (id) => post(`/me/advance-requests/${id}/cancel`),
  resetRules: () => get('/payroll/reset-rules'),
  saveResetRules: (b) => put('/payroll/reset-rules', b),
  // The pay change register (PP-13): q = { state, period, branch, department, code, source }.
  payChanges: (q) => get('/payroll/pay-changes', q),
  payChangesCsv: (q) => download(`/payroll/pay-changes${qs({ ...q, format: 'csv' })}`, `pay-changes-${q.state ?? 'approved'}.csv`),
  payChange: (id) => get(`/payroll/pay-changes/${encodeURIComponent(id)}`),
  cancelPayChange: (id, reason) => post(`/payroll/pay-changes/${encodeURIComponent(id)}/cancel`, { reason }),
  // Mass increment (PP-14): drafts, Find, the After column, Upload and Download, one approval.
  massIncrements: () => get('/payroll/pay-change-batches'),
  massIncrement: (id) => get(`/payroll/pay-change-batches/${id}`),
  createMassIncrement: (b) => post('/payroll/pay-change-batches', b),
  saveMassIncrement: (id, b) => patch(`/payroll/pay-change-batches/${id}`, b),
  findMassIncrement: (id, b) => post(`/payroll/pay-change-batches/${id}/find`, b),
  importMassIncrement: (id, csv) => post(`/payroll/pay-change-batches/${id}/rows/import`, { csv }),
  massIncrementCsv: (id, code) =>
    download(`/payroll/pay-change-batches/${id}?format=csv`, `mass-increment-${String(code).toLowerCase()}.csv`),
  submitMassIncrement: (id) => post(`/payroll/pay-change-batches/${id}/submit`),
  cancelMassIncrement: (id) => post(`/payroll/pay-change-batches/${id}/cancel`),
  // Arrear Review of a regular run (PP-21).
  arrears: (runId) => get(`/payroll/runs/${runId}/arrears`),
  arrearsCsv: (runId) => download(`/payroll/runs/${runId}/arrears?format=csv`, 'arrears.csv'),
  setArrears: (runId, employeeId, b) => patch(`/payroll/runs/${runId}/arrears/${employeeId}`, b),
  importArrears: (runId, csv) => post(`/payroll/runs/${runId}/arrears/import`, { csv }),
  stops: (q) => get('/payroll/pay-stops', q),
  /** `b`: { employeeId, category, reason, from, deductService, note, careerEventId }. */
  stop: (b) => post('/payroll/pay-stops', b),
  resumeStop: (id, b) => post(`/payroll/pay-stops/${id}/resume`, b),
  cancelStop: (id, reason) => post(`/payroll/pay-stops/${id}/cancel`, { reason }),
};
