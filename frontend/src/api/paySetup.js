import { del, download, get, put, qs } from './client';

/** The defined pay matrix (PS-25) and project pay distribution (PR-26). */
export const paySetup = {
  payMatrix: (componentCode) => get('/payroll/pay-matrix', componentCode ? { componentCode } : {}),
  savePayMatrix: (b) => put('/payroll/pay-matrix', b),
  deletePayMatrix: (componentCode, validFrom) => del(`/payroll/pay-matrix${qs({ componentCode, validFrom })}`),
  projectAllocations: () => get('/payroll/project-allocations'),
  saveProjectAllocation: (b) => put('/payroll/project-allocations', b),
  projectPay: (from, to, view) => get('/payroll/reports/project-pay', { from, to, view }),
  projectPayCsv: (from, to, view) =>
    download(`/payroll/reports/project-pay${qs({ from, to, view, format: 'csv' })}`, `project-pay-${view}-${from}-${to}.csv`),
};
