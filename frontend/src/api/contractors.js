import { del, download, get, patch, post } from './client';

/** Contractor payments (server/empora/contractors): bills, agreed rates and the overview. The directory itself is the
 * shared one in api/workforce (`workforce.contractors`). */
const csv = (q) => new URLSearchParams({ ...q, format: 'csv' });

export const contractors = {
  summary: () => get('/contractors/summary'),
  tdsCategories: (on) => get('/contractors/tds-categories', on ? { on } : {}),
  rates: (q) => get('/contractors/rates', q),
  createRate: (b) => post('/contractors/rates', b),
  endRate: (id, to) => post(`/contractors/rates/${id}/end`, { to }),
  deleteRate: (id) => del(`/contractors/rates/${id}`),
  payments: (q) => get('/contractors/payments', q),
  payment: (id) => get(`/contractors/payments/${id}`),
  createPayment: (b) => post('/contractors/payments', b),
  fromAttendance: (b) => post('/contractors/payments/from-attendance', b),
  refresh: (id) => post(`/contractors/payments/${id}/refresh`, {}),
  downloadWageSheet: (id) => download(`/contractors/payments/${id}/wage-sheet.csv`, 'wage-sheet.csv'),
  ledger: (q) => get('/contractors/reports/ledger', q),
  tdsRegister: (q) => get('/contractors/reports/tds', q),
  costCentres: (q) => get('/contractors/reports/cost-centres', q),
  // One literal path per report, so the route check (server/tests/web/test_frontend_api_paths.py) sees each one.
  downloadLedger: (q, filename) => download(`/contractors/reports/ledger?${csv(q)}`, filename),
  downloadTdsRegister: (q, filename) => download(`/contractors/reports/tds?${csv(q)}`, filename),
  downloadCostCentres: (q, filename) => download(`/contractors/reports/cost-centres?${csv(q)}`, filename),
  updatePayment: (id, b) => patch(`/contractors/payments/${id}`, b),
  submit: (id) => post(`/contractors/payments/${id}/submit`, {}),
  decide: (id, decision, reason) => post(`/contractors/payments/${id}/decide`, { decision, reason: reason || null }),
  cancel: (id, reason) => post(`/contractors/payments/${id}/cancel`, { reason: reason || null }),
  pay: (id, b) => post(`/contractors/payments/${id}/pay`, b),
  downloadBankList: () => download('/contractors/payments/bank-list.csv', 'contractor-bank-list.csv'),
  invoiceUrl: (id) => `/api/v1/contractors/payments/${id}/invoice`,
};

export const PAYMENT_STATUS = {
  draft: { label: 'Draft', tone: 'neutral' },
  pending: { label: 'Waiting for approval', tone: 'warning' },
  approved: { label: 'Approved, to pay', tone: 'info' },
  paid: { label: 'Paid', tone: 'success' },
  rejected: { label: 'Not approved', tone: 'danger' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
};

export const CONTRACTOR_KIND = {
  labour_supplier: 'Labour supplier',
  individual: 'Individual contractor',
  direct_workers: 'Contract workers paid by us',
};
export const WAGE_SHEET = 'Contract workers (wage sheet)';
export const PAY_METHOD = { bank: 'Bank transfer', cheque: 'Cheque', cash: 'Cash' };
export const RATE_BASIS = { day: 'Per day', hour: 'Per hour', job: 'Per job' };
