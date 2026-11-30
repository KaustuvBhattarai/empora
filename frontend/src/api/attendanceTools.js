import { download, get, patch, post, put, qs } from './client';

export const OUT_LABEL = { leave: 'On leave', travel: 'Travelling', wfh: 'From home', field: 'In the field' };
export const OUT_COLOR = { leave: 'blue', travel: 'grape', wfh: 'teal', field: 'orange' };

/** Set the leave order (Leave, Policies): the listed types in order. */
export const leaveOrder = (ids) => post('/leave/types/order', { ids });

export const attendanceTools = {
  policy: () => get('/attendance-tools/policy'),
  savePolicy: (p) => put('/attendance-tools/policy', p),
  penalties: (bsYear, bsMonth) => get('/attendance-tools/penalties', { bsYear, bsMonth }),
  myLate: (q = {}) => get('/attendance-tools/penalties/me', q),
  applyPenalties: (bsYear, bsMonth, employeeIds) =>
    post('/attendance-tools/penalties/apply', { bsYear, bsMonth, ...(employeeIds ? { employeeIds } : {}) }),
  reversePenalty: (id, reason) => post(`/attendance-tools/penalties/${id}/reverse`, { reason }),
  // The stored calculation of the Progressive and Direct Cut-Off policies (AT-3): Run calculation, Edit total penalty
  // days, the CSV; Send to Payroll is applyPenalties.
  penaltyReport: (q) => get('/attendance-tools/penalties', q),
  // The period is the BS month unless from and to (AD dates) say otherwise (AT-18); a recalculation keeps it.
  calculatePenalties: (bsYear, bsMonth, period) =>
    post('/attendance-tools/penalties/calculate', { bsYear, bsMonth, ...(period ? { from: period.from, to: period.to } : {}) }),
  editPenaltyLine: (id, overrideDays, note) => patch(`/attendance-tools/penalties/lines/${id}`, { overrideDays, note }),
  penaltyCsv: (q) =>
    download(`/attendance-tools/penalties/export${qs(q)}`, `late-penalty-${q.bsYear}-${String(q.bsMonth).padStart(2, '0')}.csv`),
  // Each person's attendance rules (AT-10, Rigo's Attendance Permission and Rules).
  rules: (q) => get('/attendance-tools/rules', q),
  rule: (employeeId) => get(`/attendance-tools/rules/${employeeId}`),
  saveRule: (employeeId, rule) => put(`/attendance-tools/rules/${employeeId}`, rule),
  rulesTemplate: () => download('/attendance-tools/rules/template', 'attendance-rules-template.csv'),
  checkRules: (csv, filename) => post('/attendance-tools/rules/check', { csv, ...(filename ? { filename } : {}) }),
  importRules: (csv, reason, filename) => post('/attendance-tools/rules/import', { csv, reason, ...(filename ? { filename } : {}) }),
  // Month-level attendance of the people whose ATT Mode is Manual (AT-21, Rigo's Manual Attendance Record).
  manualMonth: (q) => get('/attendance-tools/manual-month', q),
  saveManualMonth: (record) => put('/attendance-tools/manual-month', record),
  manualMonthTemplate: () => download('/attendance-tools/manual-month/template', 'manual-attendance-template.csv'),
  checkManualMonth: (bsYear, bsMonth, csv, filename) =>
    post('/attendance-tools/manual-month/check', { bsYear, bsMonth, csv, ...(filename ? { filename } : {}) }),
  importManualMonth: (bsYear, bsMonth, csv, filename) =>
    post('/attendance-tools/manual-month/import', { bsYear, bsMonth, csv, ...(filename ? { filename } : {}) }),
  // Past attendance from RigoHR (one day code per person per day), loaded as imported results.
  historyTemplate: () => download('/attendance-tools/history-import/template', 'attendance-history-template.csv'),
  checkHistory: (csv, opts = {}) => post('/attendance-tools/history-import/check', { csv, ...opts }),
  importHistory: (csv, reason, opts = {}) => post('/attendance-tools/history-import/import', { csv, reason, ...opts }),
  historyBatches: () => get('/attendance-tools/history-import/batches'),
  issues: (from, to, filters = {}) => get('/attendance-tools/issues', { from, to, ...filters }),
  issueSummary: (bsYear, bsMonth, filters = {}) => get('/attendance-tools/issues/summary', { bsYear, bsMonth, ...filters }),
  // Remind all (Rigo's Notify All): kind = absent | leave | time.
  nudgeAll: (kind, from, to, filters = {}) => post('/attendance-tools/issues/nudge-all', { kind, from, to, ...filters }),
  nudgeEmployee: (employeeId, from, to) => post('/attendance-tools/issues/nudge', { target: 'employee', employeeId, from, to }),
  nudgeApprover: (instanceId) => post('/attendance-tools/issues/nudge', { target: 'approver', instanceId }),
  // Notify All Employees / Notify All Managers: everyone the period and the filters list (type: 'time' | 'leave').
  notifyAllEmployees: (from, to, filters = {}) =>
    post('/attendance-tools/issues/nudge', { target: 'employees', all: true, from, to, ...filters }),
  notifyAllManagers: (from, to, filters = {}, type = null) =>
    post('/attendance-tools/issues/nudge', { target: 'approvers', all: true, from, to, ...filters, ...(type ? { type } : {}) }),
  checkUpload: (csv) => post('/attendance-tools/upload/check', { csv }),
  importUpload: (csv, reason, filename) => post('/attendance-tools/upload/import', { csv, reason, ...(filename ? { filename } : {}) }),
  uploads: () => get('/attendance-tools/uploads'),
  // Hand-entered attendance (manual punches and uploads) past the daily limits waits for a second HR user (SEC-C-03).
  changeRequests: (status) => get('/attendance-tools/change-requests', status ? { status } : undefined),
  cancelChangeRequest: (id) => post(`/attendance-tools/change-requests/${id}/cancel`),
  whosOut: (days = 7) => get('/attendance-tools/whos-out', { days }),
};
