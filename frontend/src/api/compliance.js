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

  openings: (fiscalYearStart) => get('/payroll/opening-balances', { fiscalYearStart }),
  saveOpening: (b) => put('/payroll/opening-balances', b),
  deleteOpening: (id) => del(`/payroll/opening-balances/${id}`),
  importOpenings: (csv) => post('/payroll/opening-balances/import', { csv }),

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
};
