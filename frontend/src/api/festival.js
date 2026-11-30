import { download, get, patch, post, qs } from './client';

/** Festival allowance rules (PS-4): Rigo's Festival income form, its estimate, and a run that pays it. */
export const festival = {
  rules: () => get('/payroll/festival-rules'),
  create: (b) => post('/payroll/festival-rules', b),
  update: (id, b) => patch(`/payroll/festival-rules/${id}`, b),
  estimate: (id, fiscalYearStart, search) =>
    get(`/payroll/festival-rules/${id}/estimate`, { fiscalYearStart, ...(search ? { search } : {}) }),
  estimateCsv: (id, code, fiscalYearStart) =>
    download(
      `/payroll/festival-rules/${id}/estimate${qs({ fiscalYearStart, format: 'csv' })}`,
      `festival-${code.toLowerCase()}-${fiscalYearStart}.csv`,
    ),
  run: (id, b) => post(`/payroll/festival-rules/${id}/run`, b),
};
