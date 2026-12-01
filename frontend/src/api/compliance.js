import { del, download, get, patch, post, put } from './client';

const qs = (o) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== '') p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : '';
};

export const compliance = {
  optimumMine: () => get('/payroll/optimum-cit/me'),
  optimumAll: (q = {}) => get(`/payroll/optimum-cit${qs(q)}`),
  applyCit: (b) => post('/payroll/optimum-cit/apply', b),
  applyCitMany: (b) => post('/payroll/optimum-cit/apply-many', b),
  citPlans: (q) => get(`/payroll/cit-plans${qs(q)}`),
  citPlan: (id) => get(`/payroll/cit-plans/${id}`),
  saveCitPlan: (b) => put('/payroll/cit-plans', b),
  importCitPlans: (csv) => post('/payroll/cit-plans/import', { csv }),
  citPlansCsv: (fy) => download(`/payroll/cit-plans${qs({ fy, format: 'csv' })}`, `cit-plans-${fy}.csv`),
  myCitRequests: () => get('/me/cit-requests'),
  requestCit: (b) => post('/me/cit-requests', b),
  cancelCitRequest: (id) => post(`/me/cit-requests/${id}/cancel`),

  // Insurance policies (PP-19).
  policies: (q) => get(`/payroll/insurance-policies${qs(q)}`),
  policiesCsv: (q) => download(`/payroll/insurance-policies${qs({ ...q, format: 'csv' })}`, `insurance-${q.fy}.csv`),
  addPolicy: (b) => post('/payroll/insurance-policies', b),
  updatePolicy: (id, b) => patch(`/payroll/insurance-policies/${id}`, b),
  renewPolicy: (id, b) => post(`/payroll/insurance-policies/${id}/renew`, b),
  importPolicies: (csv) => post('/payroll/insurance-policies/import', { csv }),
  policyDocumentUrl: (id) => `/api/v1/payroll/insurance-policies/${id}/document`,
  myPolicies: () => get('/me/insurance-policies'),
  requestPolicy: (b) => post('/me/insurance-policies', b),
  cancelPolicyRequest: (id) => post(`/me/insurance-policies/${id}/cancel`),

  openings: (fiscalYearStart, search) => get('/payroll/opening-balances', { fiscalYearStart, ...(search ? { search } : {}) }),
  openingsCsv: (fiscalYearStart) =>
    download(`/payroll/opening-balances${qs({ fiscalYearStart, format: 'csv' })}`, `opening-balances-${fiscalYearStart}.csv`),
  saveOpening: (b) => put('/payroll/opening-balances', b),
  deleteOpening: (id) => del(`/payroll/opening-balances/${id}`),
  importOpenings: (csv, fiscalYearStart) => post(`/payroll/opening-balances/import${qs({ fiscalYearStart })}`, { csv }),
  // AD-3: the same file checked first: each row as it would be saved, and the rows that are wrong; nothing saved.
  checkOpenings: (csv, fiscalYearStart) => post(`/payroll/opening-balances/import${qs({ fiscalYearStart, dryRun: 1 })}`, { csv }),

  holds: (status = 'open') => get('/payroll/holds', { status }),
  hold: (runId, employeeId, reason) => post(`/payroll/runs/${runId}/holds`, { employeeId, reason }),
  release: (id, mode, note) => post(`/payroll/holds/${id}/release`, { mode, ...(note ? { note } : {}) }),
  cancelHold: (id, reason) => post(`/payroll/holds/${id}/cancel`, reason ? { reason } : {}),
  // Rigo's Defer Payment (PP-23): a month's pay held before or after its run is calculated.
  defer: (employeeId, bsYear, bsMonth, note) => post('/payroll/holds', { employeeId, bsYear, bsMonth, note }),

  // format: detail | gross | gross_net (salary certificate); without one the company's default.
  certificateUrl: (employeeId, kind, fiscalYearStart, purpose, format) =>
    `/api/v1/payroll/certificates/${employeeId}${qs({ kind, fiscalYearStart, purpose, format })}`,
  letterSettings: () => get('/payroll/letter-settings'),
  saveLetterSettings: (b) => put('/payroll/letter-settings', b),

  // Payroll reports (PR-11): every report takes the shared filters as query parameters; the download is the same
  // query with format=csv.
  periods: () => get('/payroll/reports/periods'),
  filterOptions: () => get('/payroll/reports/filter-options'),
  report: (report, params) => get(`/payroll/reports/${report}`, params),
  reportCsv: (report, params, filename) => download(`/payroll/reports/${report}${qs({ ...params, format: 'csv' })}`, filename),
  variance: (params) => get('/payroll/reports/pay-variance', params),
  leaveLiability: (params) => get('/payroll/reports/leave-liability', params),
  fixedTax: () => get('/payroll/reports/fixed-tax'),
  fixedTaxCsv: () => download(`/payroll/reports/fixed-tax${qs({ format: 'csv' })}`, 'fixed-tax-employees.csv'),
  // Salary Transfer Sheet of a locked run (PR-4): Bank Pay of one bank, Cash Pay, held pay; stored bank files.
  transfer: (runId, params) => get(`/payroll/runs/${runId}/transfer`, params),
  transferCsv: (runId, params, filename) => download(`/payroll/runs/${runId}/transfer${qs({ ...params, format: 'csv' })}`, filename),
  bankFiles: (runId) => get(`/payroll/runs/${runId}/bank-files`),
  makeBankFile: (runId, bank) => post(`/payroll/runs/${runId}/bank-files`, { bank }),
  bankFile: (id, filename) => download(`/payroll/bank-files/${id}`, filename),
  // Bank transfer history (PP-26): every batch, and the bank's answer as HR records it.
  bankHistory: (params) => get('/payroll/bank-files', params),
  setBankStatus: (id, body) => patch(`/payroll/bank-files/${id}`, body),
  // Approved expense claims waiting to be paid, by bank, and the bank file that pays them outside payroll (PP-26).
  expenseTransfer: () => get('/payroll/expense-transfer'),
  makeExpenseBankFile: (bank) => post('/payroll/expense-bank-files', { bank }),
  // Remote-area postings (PR-23).
  remoteAreaPostings: (params) => get('/payroll/remote-area-postings', params),
  addRemoteAreaPosting: (body) => post('/payroll/remote-area-postings', body),
  updateRemoteAreaPosting: (id, body) => patch(`/payroll/remote-area-postings/${id}`, body),
  deleteRemoteAreaPosting: (id) => del(`/payroll/remote-area-postings/${id}`),
  // Rigo's Employee Tax Summary and Annual Tax Details for one employee (PR-14).
  employeeTax: (employeeId, bsYear, bsMonth) => get('/payroll/reports/employee-tax', { employeeId, bsYear, bsMonth }),
  employeeAnnualTax: (employeeId, fiscalYearStart) => get('/payroll/reports/employee-annual-tax', { employeeId, fiscalYearStart }),
  // Leave estimated liability (PR-6) as CSV; q: {asOf | bsYear+bsMonth, leaveTypeId} and the shared filters.
  leaveLiabilityCsv: (q = {}) =>
    download(`/payroll/reports/leave-liability${qs({ ...q, format: 'csv' })}`, `leave-liability-${q.asOf ?? 'today'}.csv`),
  // RigoHR's Retirement Settlement Sheet (PR-8); q: {from, to (YYYY-MM BS), branchId, orgUnitId}.
  settlements: (q = {}) => get(`/payroll/reports/settlements${qs(q)}`),
  settlementsCsv: (q = {}) =>
    download(`/payroll/reports/settlements${qs({ ...q, format: 'csv' })}`, `settlement-sheet-${q.from ?? ''}-${q.to ?? ''}.csv`),
  leaveEncashments: (q = {}) => get(`/payroll/reports/leave-encashments${qs(q)}`),
  leaveEncashmentsCsv: (q = {}) =>
    download(`/payroll/reports/leave-encashments${qs({ ...q, format: 'csv' })}`, `leave-encashed-${q.bsYear ?? 'year'}.csv`),
};
