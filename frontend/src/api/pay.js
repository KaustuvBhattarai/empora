import { get, post } from './client';

/** Pay on the employee record (PS-8) and standing stops of pay (PP-5). */
export const pay = {
  employee: (id) => get(`/payroll/employees/${id}/pay`),
  /** `b`: { code, amount, from, reasonCode, note, untilBsYear, untilBsMonth }. */
  revise: (id, b) => post(`/payroll/employees/${id}/pay/revise`, b),
  /** `b`: { codes, fromBsYear, fromBsMonth }. */
  assign: (id, b) => post(`/payroll/employees/${id}/pay/assign`, b),
  /** `b`: { code, fromBsYear, fromBsMonth, reasonCode, note }. */
  disable: (id, b) => post(`/payroll/employees/${id}/pay/disable`, b),
  remove: (id, code) => post(`/payroll/employees/${id}/pay/remove`, { code }),
  history: (id, code) => get(`/payroll/employees/${id}/pay/history`, { code }),

  /** `q`: { tab: stopped | history | cancelled, employeeId }. */
  stops: (q) => get('/payroll/pay-stops', q),
  /** `b`: { employeeId, category, reason, from, deductService, note, careerEventId }. */
  stop: (b) => post('/payroll/pay-stops', b),
  resumeStop: (id, b) => post(`/payroll/pay-stops/${id}/resume`, b),
  cancelStop: (id, reason) => post(`/payroll/pay-stops/${id}/cancel`, { reason }),
};
