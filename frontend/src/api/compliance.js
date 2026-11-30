import { del, download, get, post, put } from './client';

const qs = (o) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== '') p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : '';
};

export const compliance = {
  optimumMine: () => get('/payroll/optimum-cit/me'),
  optimumAll: () => get('/payroll/optimum-cit'),
  applyCit: (b) => post('/payroll/optimum-cit/apply', b),

  openings: (fiscalYearStart, search) => get('/payroll/opening-balances', { fiscalYearStart, ...(search ? { search } : {}) }),
  openingsCsv: (fiscalYearStart) =>
    download(`/payroll/opening-balances${qs({ fiscalYearStart, format: 'csv' })}`, `opening-balances-${fiscalYearStart}.csv`),
  saveOpening: (b) => put('/payroll/opening-balances', b),
  deleteOpening: (id) => del(`/payroll/opening-balances/${id}`),
  importOpenings: (csv, fiscalYearStart) => post(`/payroll/opening-balances/import${qs({ fiscalYearStart })}`, { csv }),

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
