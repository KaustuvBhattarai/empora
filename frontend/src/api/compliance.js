import { del, download, get, post, put } from './client';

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

  openings: (fiscalYearStart) => get('/payroll/opening-balances', { fiscalYearStart }),
  saveOpening: (b) => put('/payroll/opening-balances', b),
  deleteOpening: (id) => del(`/payroll/opening-balances/${id}`),
  importOpenings: (csv) => post('/payroll/opening-balances/import', { csv }),

  holds: (status = 'open') => get('/payroll/holds', { status }),
  hold: (runId, employeeId, reason) => post(`/payroll/runs/${runId}/holds`, { employeeId, reason }),
  release: (id, mode, note) => post(`/payroll/holds/${id}/release`, { mode, ...(note ? { note } : {}) }),
  cancelHold: (id) => post(`/payroll/holds/${id}/cancel`),

  certificateUrl: (employeeId, kind, fiscalYearStart, purpose) =>
    `/api/v1/payroll/certificates/${employeeId}${qs({ kind, fiscalYearStart, purpose })}`,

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
};
