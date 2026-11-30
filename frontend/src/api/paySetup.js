import { del, get, put, qs } from './client';

/** The defined pay matrix (PS-25). */
export const paySetup = {
  payMatrix: (componentCode) => get('/payroll/pay-matrix', componentCode ? { componentCode } : {}),
  savePayMatrix: (b) => put('/payroll/pay-matrix', b),
  deletePayMatrix: (componentCode, validFrom) => del(`/payroll/pay-matrix${qs({ componentCode, validFrom })}`),
};
