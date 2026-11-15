import { del, get, post } from './client';
export const security = {
  login: (email, password) => post('/auth/login', { email, password }),
  // Workers: the employee code (and the company code where the code is used in several companies) with a PIN or password.
  loginCode: (b) => post('/auth/login/code', b),
  loginTwoFactor: (challenge, code) => post('/auth/login/2fa', { challenge, code }),
  status: () => get('/auth/2fa'),
  setup: () => post('/auth/2fa/setup'),
  enable: (code) => post('/auth/2fa/enable', { code }),
  recoveryCodes: (code) => post('/auth/2fa/recovery-codes', { code }),
  disable: (password, code) => post('/auth/2fa/disable', { password, code }),
  sessions: () => get('/auth/sessions'),
  revokeSession: (id) => del(`/auth/sessions/${id}`),
  revokeOthers: () => post('/auth/sessions/revoke-others'),
  resetUser: (userId, reason) => post(`/auth/users/${userId}/2fa/reset`, { reason }),
};

// ---------------------------------------------------------------- tax savings

export const taxSavings = {
  get: (fiscalYearStart) => get('/payroll/tax-savings', { fiscalYearStart }),
  submit: (b) => post('/payroll/tax-savings', b),
  cancel: (id) => post(`/payroll/tax-savings/${id}/cancel`),
  estimate: (b) => post('/payroll/tax-savings/estimate', b),
  fileUrl: (requestId, fileId) => `/api/v1/payroll/tax-savings/${requestId}/files/${fileId}`,
};
