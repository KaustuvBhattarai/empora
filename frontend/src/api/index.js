import { api, del, download, get, patch, post, put, qs } from './client';
import { deviceHeaders } from '../lib/deviceToken';
import { approvalsChanged } from '../lib/events';
export const auth = {
  login: (email, password) => post('/auth/login', { email, password }),
  logout: () => post('/auth/logout'),
  me: () => get('/auth/me'),
  changePassword: (currentPassword, newPassword) => post('/auth/change-password', { currentPassword, newPassword }),
  users: (q = {}) => get(`/auth/users${qs(q)}`),
  createUser: (b) => post('/auth/users', b),
  // Accounts from employee records (AD-7): created pending; an invitation goes only when HR presses Invite.
  userCandidates: (q = {}) => get(`/auth/users/candidates${qs(q)}`),
  createAccounts: (employeeIds) => post('/auth/users/bulk', { employeeIds }),
  inviteUsers: (userIds, method) => post('/auth/users/invite', { userIds, method }),
  updateUser: (id, b) => patch(`/auth/users/${id}`, b),
  // Password recovery (docs/security/remediation/account-recovery.md). HR's reset answers the secret once.
  recovery: () => get('/auth/password/recovery'),
  forgotPassword: (email) => post('/auth/password/forgot', { email }),
  checkResetLink: (token) => post('/auth/password/reset/check', { token }),
  resetPassword: (token, newPassword) => post('/auth/password/reset', { token, newPassword }),
  resetUserPassword: (id, method, reason) => post(`/auth/users/${id}/password/reset`, { method, reason }),
};

export const employees = {
  list: (q) => get('/employees', q),
  // The filtered, sorted list as a CSV (streamed by the server and audited there).
  exportCsv: (q) => download(`/employees${qs({ ...q, page: undefined, pageSize: undefined, format: 'csv' })}`, 'employees.csv'),
  get: (id) => get(`/employees/${id}`),
  sensitive: (id) => get(`/employees/${id}/sensitive`),
  create: (b) => post('/employees', b),
  // The code the company's numbering offers for a new employee ({ code } or { code: null }).
  nextCode: () => get('/employees/next-code'),
  update: (id, b) => patch(`/employees/${id}`, b),
  importCsv: (csv, dryRun) => post(`/employees/import${dryRun ? '?dryRun=true' : ''}`, { csv }),
  assignments: (id) => get(`/employees/${id}/assignments`),
  audit: (id) => get(`/employees/${id}/audit`),
};

export const attendance = {
  days: (employeeId, from, to) => get('/attendance/days', { employeeId, from, to }),
  // Employee Attendance Check: {days, summary} with an optional type (absent, time_issue, leave, present, late, early_out).
  check: (q) => get('/attendance/days', q),
  checkCsv: (q, filename) => download(`/attendance/days${qs({ ...q, format: 'csv' })}`, filename),
  // Overnight attendance check (Night shifts): the three-day view, and moving a punch to its day or the day before.
  overnight: (q) => get('/attendance/overnight', q),
  movePunch: (id, body) => post(`/attendance/punches/${id}/move`, body),
  punches: (employeeId, from, to) => get('/attendance/punches', { employeeId, from, to }),
  // RigoHR's Delete attendance (AT-24): 201 removed, or 202 {pending, message} when a second HR user must approve.
  voidPunch: (punchId, reason) => post(`/attendance/punches/${punchId}/void`, { reason }),
  recompute: (employeeId, localDate) => post('/attendance/recompute', { employeeId, localDate }),
  recomputeRange: (employeeIds, from, to) => post('/attendance/recompute-range', { employeeIds, from, to }),
  exceptions: (from, to, status, filter) => get('/attendance/exceptions', { from, to, status, filter }),
  // Recalculate chosen (employee, day) pairs in one request: [{ employeeId, localDate }].
  recomputeDays: (days) => post('/attendance/recompute-days', { days }),
  // filters: { branchId, orgUnitId, employeeId, source } (RigoHR Daily Attendance, AT-7).
  today: (date, opts, filters) => get('/attendance/today', { date, ...filters }, opts),
};

// Remote and hybrid work, and flexi settlement (AT-22; RigoHR Remote work settings, Remote employees, Remote requests
// and Flexi settlement).
export const remote = {
  categories: () => get('/attendance/remote/categories'),
  createCategory: (b) => post('/attendance/remote/categories', b),
  updateCategory: (id, b) => patch(`/attendance/remote/categories/${id}`, b),
  deleteCategory: (id) => del(`/attendance/remote/categories/${id}`),
  assignments: (q) => get('/attendance/remote/assignments', q),
  assign: (b) => post('/attendance/remote/assignments', b),
  unassign: (id) => del(`/attendance/remote/assignments/${id}`),
  requests: (q) => get('/attendance/remote/requests', q),
  // The work-from-home form: the person's category on the day and the requests used against its limits.
  me: (date, employeeId) => get('/attendance/remote/me', { date, employeeId }),
};

export const flexi = {
  calculate: (bsYear, bsMonth) => get('/attendance/flexi/settlement', { bsYear, bsMonth }),
  post: (b) => post('/attendance/flexi/settlement', b),
  history: (bsYear, bsMonth) => get('/attendance/flexi/settlement/history', { bsYear, bsMonth }),
  reverse: (id, reason) => post(`/attendance/flexi/settlement/${id}/reverse`, { reason }),
};

export const punch = {
  create: (b) => api('POST', '/punch', b, { headers: deviceHeaders() }),
  today: () => get('/punch/today'),
  remote: (q) => get('/punch/remote', q),
  photoUrl: (id) => `/api/v1/punch/photos/${id}`,
  manual: (b) => post('/punch/manual', b),
};

export const leave = {
  types: (q) => get('/leave/types', q),
  // The types a person can be given (apply and assign forms): active, for their gender and employment status.
  eligibleTypes: (q) => get('/leave/eligible-types', q),
  createType: (b) => post('/leave/types', b),
  updateType: (id, b) => patch(`/leave/types/${id}`, b),
  balances: (employeeId) => get('/leave/balances', { employeeId }),
  preview: (q) => get('/leave/preview', q),
  request: (b) => post('/leave/requests', b),
  requests: (q) => get('/leave/requests', q),
  // HR's Leave Requests list: one tab (stage), the filter bar, a sort column and one page ({requests, total, page, pageSize}).
  requestsPage: (q) => get('/leave/requests', { page: 1, ...q }),
  // The same tab and filters as CSV (every row, not only the page shown).
  requestsCsv: (q, filename) => download(`/leave/requests${qs({ ...q, page: undefined, format: 'csv' })}`, filename),
  cancel: (id, reason) => post(`/leave/requests/${id}/cancel`, { reason }),
  // HR assigns leave: approved at once (approveNow, the default) or sent through the employee's chain (LV-9).
  assign: (b) => post('/leave/requests/assign', b),
  // HR edits an approved request: it is cancelled and replaced in one step (LV-10).
  edit: (id, b) => post(`/leave/requests/${id}/edit`, b),
  // Current leave balances (LV-12): the grid, one employee's year summary, and the log with a running balance.
  balanceGrid: (q) => get('/leave/balances/grid', q),
  balanceGridCsv: (q, filename) => download(`/leave/balances/grid${qs({ ...q, format: 'csv' })}`, filename),
  balanceYear: (employeeId, leaveYear) => get('/leave/balances/year', { employeeId, leaveYear }),
  ledgerPage: (employeeId, leaveTypeId, leaveYear, page) =>
    get('/leave/ledger', { employeeId, ...(leaveTypeId ? { leaveTypeId } : {}), ...(leaveYear ? { leaveYear } : {}), page: page ?? 1 }),
  adjust: (b) => post('/leave/adjust', b),
  ledger: (employeeId, leaveTypeId) => get('/leave/ledger', leaveTypeId ? { employeeId, leaveTypeId } : { employeeId }),
  teamCalendar: (from, to) => get('/leave/team-calendar', { from, to }),
  // The certificate file of a request (opens in a new tab; the server checks who may read it).
  attachmentUrl: (requestId) => `/api/v1/leave/requests/${requestId}/attachment`,
  yearEnd: (asOf) => get('/leave/year-end', { asOf }),
  applyYearEnd: (asOf) => post('/leave/year-end', { asOf }),
  // Opening balances at go-live (AD-3): the imported rows, the template, and the import with its dry run.
  openings: (q = {}) => get(`/leave/openings${qs(q)}`),
  openingsTemplate: () => download('/leave/openings/template.csv', 'opening-leave-balances.csv'),
  importOpenings: (csv, { dryRun, goLiveMonth } = {}) =>
    post(`/leave/openings/import${qs({ dryRun: dryRun ? 1 : undefined, goLiveMonth })}`, { csv }),
  // Year-end encashment lines waiting for (or paid by) a pay run, and cancelling a waiting one (LV-3).
  encashments: (q) => get('/leave/encashments', q),
  cancelEncashment: (id, reason) => post(`/leave/encashments/${id}/cancel`, { reason }),
  // Dates on which no day off is charged as sandwich leave (LV-1).
  sandwichExceptions: (q) => get('/leave/sandwich-exceptions', q),
  addSandwichException: (b) => post('/leave/sandwich-exceptions', b),
  removeSandwichException: (id) => del(`/leave/sandwich-exceptions/${id}`),
  // Balances as of a month end (LV-6): the grid, new closing balances, the CSV and the import from a file.
  monthEnd: (q) => get('/leave/adjustments', q),
  setClosingBalances: (b) => post('/leave/adjustments', b),
  monthEndCsv: (q, filename) => download(`/leave/adjustments${qs({ ...q, format: 'csv' })}`, filename),
  importBalances: (file, dryRun, reason) => {
    const form = new FormData();
    form.append('file', file);
    form.append('dryRun', dryRun ? 'true' : 'false');
    if (reason) form.append('reason', reason);
    return post('/leave/adjustments/import', form);
  },
};

/** Passes an answer through after telling the menu that an approval was decided (lib/events). */
const decided = (r) => {
  approvalsChanged();
  return r;
};

export const workflow = {
  inbox: () => get('/workflow/inbox'),
  // How many approvals the person can decide now (the menu badge), without the cards.
  inboxCount: (opts) => get('/workflow/inbox/count', undefined, opts),
  detail: (id) => get(`/workflow/${id}`),
  // A decision anywhere (Approvals, a profile's pending change, OT slips, timesheets) refreshes the menu's count.
  approve: (id, b) => post(`/workflow/${id}/approve`, b ?? {}).then(decided),
  reject: (id, reason) => post(`/workflow/${id}/reject`, { reason }).then(decided),
  bulkApprove: (ids) => post('/workflow/bulk-approve', { ids }).then(decided),
  // The approval tracker (EV-7, HR and admin): every request by state, its CSV, and HR's overrides with a note.
  tracker: (q = {}) => get('/workflow/tracker', q),
  trackerCsv: (q = {}, filename = 'approval-tracker.csv') =>
    download(`/workflow/tracker.csv${qs({ ...q, page: undefined, pageSize: undefined })}`, filename),
  forceApprove: (id, note) => post(`/workflow/${id}/force-approve`, { note }).then(decided),
  reassign: (id, userId, note) => post(`/workflow/${id}/reassign`, { userId, note }).then(decided),
  cancel: (id, note) => post(`/workflow/${id}/cancel`, { note }).then(decided),
  candidates: () => get('/workflow/delegates/candidates'),
};

/** Every request of the company, with its state and step; HR assign and posting to a payroll month (PP-17). */
export const requests = {
  list: (q) => get('/requests', q),
  csv: (q) => download(`/requests${qs({ ...q, format: 'csv' })}`, 'requests.csv'),
  assign: (type, b) => post(`/requests/${type}`, b),
  post: (b) => post('/requests/post', b),
  unpost: (id) => post(`/requests/${id}/unpost`),
};

export const regularisation = {
  create: (b) => post('/regularisation', b),
  list: (q) => get('/regularisation', q),
  // HR's Time Requests: one tab and page at a time, and its CSV (every row of the tab and filters).
  page: (q) => get('/regularisation', { page: 1, ...q }),
  csv: (q, filename) => download(`/regularisation${qs({ ...q, page: undefined, pageSize: undefined, format: 'csv' })}`, filename),
  cancel: (id) => post(`/regularisation/${id}/cancel`),
  // HR's Assign Time: approved at once (202 {pending, message} past the day's limits for hand-entered attendance).
  assign: (b) => post('/regularisation/assign', b),
  // What the device recorded on each day from `from` to `to`, for one employee.
  recorded: (q) => get('/regularisation/recorded', q),
};

// `expectedStatus` is the slip status the reviewer saw: a slip someone else decided meanwhile answers 409 (SEC-A-22).
const withExpected = (b, expectedStatus) => (expectedStatus ? { ...b, expectedStatus } : b);
export const ot = {
  policy: () => get('/ot/policy'),
  request: (b) => post('/ot/requests', b),
  requestMany: (b) => post('/ot/requests/bulk', b),
  // Rigo's Assign Overtime (AT-17): approved at once without the chain, shown as "Admin".
  assign: (b) => post('/ot/requests/assign', b),
  // Overtime types (Rigo's Overtime Types): name, code, multiplier and the earning they post to.
  types: (q) => get('/ot/types', q),
  addType: (b) => post('/ot/types', b),
  saveType: (id, b) => put(`/ot/types/${id}`, b),
  archiveType: (id, archived) => post(`/ot/types/${id}/archive`, { archived }),
  deleteType: (id) => del(`/ot/types/${id}`),
  autoRules: () => get('/ot/auto-rules'),
  saveAutoRules: (b) => put('/ot/auto-rules', b),
  updateRequest: (id, b) => patch(`/ot/requests/${id}`, b),
  requests: (q) => get('/ot/requests', q),
  cancelRequest: (id) => post(`/ot/requests/${id}/cancel`),
  unapproved: (q) => get('/ot/unapproved', q),
  slips: (q) => get('/ot/slips', q),
  approveSlip: (id, approvedMin, expectedStatus) =>
    post(`/ot/slips/${id}/approve`, withExpected(approvedMin !== undefined ? { approvedMin } : {}, expectedStatus)),
  bulkApproveSlips: (ids, expectedStatus) => post('/ot/slips/bulk-approve', withExpected({ ids }, expectedStatus)),
  rejectSlip: (id, reason, expectedStatus) => post(`/ot/slips/${id}/reject`, withExpected({ reason }, expectedStatus)),
  compOff: (id, expectedStatus) => post(`/ot/slips/${id}/comp-off`, withExpected({}, expectedStatus)),
  // Employee's own approved public-holiday overtime as substitute leave (holiday-work setting "employee's choice").
  substituteLeave: (id) => post(`/ot/slips/${id}/substitute-leave`),
  registerCsv: (from, to, status) =>
    download(
      `/ot/register?from=${from}&to=${to}&format=csv${status ? `&status=${status}` : ''}`,
      `ot-register-${from}_${to}${status ? `-${status}` : ''}.csv`,
    ),
};

export const shifts = {
  list: (q) => get('/shifts', q),
  create: (b) => post('/shifts', b),
  update: (id, b) => patch(`/shifts/${id}`, b),
  versions: (id) => get(`/shifts/${id}/versions`),
  remove: (id) => del(`/shifts/${id}`),
  assign: (employeeId, shiftId, from) => post('/shifts/assign', { employeeId, shiftId, from }),
  workCategory: (q) => get('/shifts/assignments', q),
  workCategoryCsv: (q, filename) => download(`/shifts/assignments${qs({ ...q, format: 'csv' })}`, filename),
  holidays: (q) => get('/shifts/holidays', q),
  createHoliday: (b) => post('/shifts/holidays', b),
  updateHoliday: (id, b) => patch(`/shifts/holidays/${id}`, b),
  /** Cancels the holiday (the row is kept with the reason); adding the same holiday again restores it. */
  deleteHoliday: (id, reason, wholeSeries) =>
    del(
      `/shifts/holidays/${id}`,
      reason || wholeSeries ? { ...(reason ? { reason } : {}), ...(wholeSeries ? { wholeSeries } : {}) } : undefined,
    ),
  /**
   * Adds the year's official holidays. Holidays on days not fixed by official months yet come back in heldProjected;
   * pass projectedOverride {reason} to add them anyway (audited).
   */
  importHolidays: (bsYear, projectedOverride) =>
    post('/shifts/holidays/import-default', projectedOverride ? { bsYear, projectedOverride } : { bsYear }),
  /** The official list for a BS year against the company's holidays: {available, years, total, missing, awaitingNotice, corrections}. */
  holidayDefaults: (bsYear) => get('/shifts/holidays/defaults', { bsYear }),
  applyHolidayDefaults: (bsYear, keys) => post('/shifts/holidays/defaults/apply', { bsYear, keys }),
  /** The company's holiday calendars, one per BS year, draft or published, with their counts. */
  holidayCalendars: () => get('/shifts/holiday-calendars'),
  holidayCalendar: (bsYear) => get(`/shifts/holiday-calendars/${bsYear}`),
  createHolidayCalendar: (bsYear, note) => post('/shifts/holiday-calendars', note ? { bsYear, note } : { bsYear }),
  /** The Labour Act Sec 41 check of a year's calendar, per employee (a draft is checked as if published). */
  holidaySec41: (bsYear) => get(`/shifts/holiday-calendars/${bsYear}/sec41`),
  /** Publishes a draft calendar: its holidays start to apply and their days are recalculated. */
  publishHolidayCalendar: (bsYear, note) => post(`/shifts/holiday-calendars/${bsYear}/publish`, note ? { note } : {}),
  /** Who elected an optional holiday (HR). */
  holidayElectors: (id) => get(`/shifts/holidays/${id}/elections`),
  /** The optional holidays one employee can take ({employeeId?, from?, to?}; default: the caller, a year from today). */
  holidayElections: (q) => get('/shifts/holiday-elections', q),
  electHoliday: (holidayId, employeeId) => post('/shifts/holiday-elections', employeeId ? { holidayId, employeeId } : { holidayId }),
  withdrawHolidayElection: (id) => del(`/shifts/holiday-elections/${id}`),
  /** Holiday changes that reach locked payroll ({status?: open|arrears|dismissed|all, from?, to?, employeeId?}). */
  holidayAdjustments: (q) => get('/shifts/holiday-adjustments', q),
  /** No pay change for an item (payroll roles; the reason is kept). */
  dismissHolidayAdjustment: (id, reason) => post(`/shifts/holiday-adjustments/${id}/dismiss`, { reason }),
  /** Pays or recovers the difference in an open payroll run as an ARREARS one-time input ({runId, amount, note?}). */
  settleHolidayAdjustment: (id, b) => post(`/shifts/holiday-adjustments/${id}/settle`, b),
  /** The BS month lengths in force and each month's status ({version, months, status, canCorrect}). */
  bsCalendar: () => get('/shifts/bs-calendar'),
  /** A BS year's months with their provenance (status, source, note, verification). */
  bsCalendarMonths: (year) => get('/shifts/bs-calendar/months', { year }),
  /** Calendar corrections (platform administrators): list, preview (diff and impact), propose, withdraw. */
  bsCorrections: () => get('/shifts/bs-calendar/corrections'),
  previewBsCorrection: (months) => post('/shifts/bs-calendar/corrections/preview', { months }),
  proposeBsCorrection: (months, reason) => post('/shifts/bs-calendar/corrections', { months, reason }),
  cancelBsCorrection: (id) => post(`/shifts/bs-calendar/corrections/${id}/cancel`),
  locations: () => get('/shifts/locations'),
  createLocation: (b) => post('/shifts/locations', b),
  updateLocation: (id, b) => patch(`/shifts/locations/${id}`, b),
  deleteLocation: (id) => del(`/shifts/locations/${id}`),
  calendar: (from, to, employeeId) => get('/shifts/calendar', { from, to, employeeId }),
  roster: (from, to, branchId) => get('/shifts/roster', { from, to, branchId }),
  saveRoster: (rows) => put('/shifts/roster', { rows }),
  clearRoster: (employeeId, localDate) => del('/shifts/roster', { employeeId, localDate }),
  copyWeek: (weekStart) => post('/shifts/roster/copy-week', { weekStart }),
  publish: (from, to) => post('/shifts/roster/publish', { from, to }),
};

export const devices = {
  list: () => get('/devices'),
  /** Add a terminal before its first contact: {serialNo, vendor, name?, branchId?, sourceCidr?, expiresInHours?}. */
  register: (b) => post('/devices', b),
  activate: (id, b) => post(`/devices/${id}/activate`, b),
  /** Bind the terminal to an address or network, or clear the binding with null (learned again at its next contact). */
  setSource: (id, cidr) => put(`/devices/${id}/source`, { cidr }),
  disable: (id) => post(`/devices/${id}/disable`),
  mappings: (id) => get(`/devices/${id}/mappings`),
  map: (id, b) => post(`/devices/${id}/map`, b),
  unmapped: () => get('/devices/punches/unmapped'),
  commands: (id) => get(`/devices/${id}/commands`),
  command: (id, command) => post(`/devices/${id}/commands`, { command }),
  /** CLEAR LOG: becomes a request a second person approves in the Approvals inbox. */
  requestCommand: (id, command, reason) => post(`/devices/${id}/commands`, { command, reason }),
  commandRequests: (id) => get(`/devices/${id}/command-requests`),
  syncUsers: (id) => post(`/devices/${id}/sync-users`),
  issueKey: (id) => post(`/devices/${id}/key`),
  /** Punches the gateway held back (clock ahead, older than the window, locked day). */
  quarantine: (q) => get('/devices/punches/quarantine', q),
  acceptPunch: (id, note) => post(`/devices/punches/quarantine/${id}/accept`, note ? { note } : {}),
  acceptPunches: (ids, note) => post('/devices/punches/quarantine/accept', note ? { ids, note } : { ids }),
  rejectPunch: (id, note) => post(`/devices/punches/quarantine/${id}/reject`, { note }),
};

export const notifications = {
  list: (q, opts) => get('/notifications', q, opts),
  read: (id) => post(`/notifications/${id}/read`),
  readAll: () => post('/notifications/read-all'),
  /** The wording of an automatic notification (HR): subject, body, placeholders and the default. */
  template: (key) => get(`/notifications/templates/${key}`),
  saveTemplate: (key, b) => put(`/notifications/templates/${key}`, b),
};

export const dashboard = {
  executive: () => get('/dashboard/executive'),
  // RigoHR's Leave & Time dashboard (AT-16): date is today, yesterday or the day before.
  leaveTime: (date) => get('/dashboard/leave-time', date ? { date } : undefined),
  whereabout: (employeeId) => get('/dashboard/whereabout', { employeeId }),
  // Rigo's Core HR dashboard (CH-21): scope 'company' or 'group'.
  workforce: (scope) => get('/dashboard/workforce', { scope }),
  me: () => get('/dashboard/me'),
  // The self-service Home cards (CH-25): next holidays, requests waiting, team events.
  meCards: () => get('/dashboard/me/cards'),
};

export const settings = {
  company: () => get('/settings/company'),
  all: () => get('/settings'),
  put: (key, value) => put(`/settings/${key}`, value),
  // Configuration summary (AD-9).
  summary: () => get('/settings/summary'),
  previewAttendance: (policy, from, to) => post('/settings/preview/attendance', { policy, from, to }),
  branches: () => get('/settings/branches'),
  createBranch: (b) => post('/settings/branches', b),
  orgUnits: () => get('/settings/org-units'),
  createOrgUnit: (b) => post('/settings/org-units', b),
};

export const reports = {
  json: (name, q) => get(`/reports/${name}`, q),
  csv: (name, q, filename) => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(q)) if (v !== undefined && v !== null) p.set(k, String(v));
    p.set('format', 'csv');
    return download(`/reports/${name}?${p.toString()}`, filename);
  },
};

/** HR data imports (Settings › Data import): a template, then upload, verify and import a job. */
export const imports = {
  kinds: () => get('/imports/kinds'),
  jobs: (kind) => get('/imports', { kind }),
  job: (id, rows) => get(`/imports/${id}`, { rows }),
  fields: (category) => get('/imports/selective/fields', { category }),
  template: (kind, q, filename) => download(`/imports/${kind}/template${qs(q)}`, filename),
  upload: (kind, options, file) => {
    const form = new FormData();
    form.set('kind', kind);
    form.set('options', JSON.stringify(options ?? {}));
    form.set('file', file);
    return api('POST', '/imports', form);
  },
  apply: (id) => post(`/imports/${id}/apply`),
  cancel: (id) => post(`/imports/${id}/cancel`),
};

export const payroll = {
  salariesCsv: (q) => download(`/payroll/assignments.csv${qs(q)}`, 'salaries.csv'),
  rules: (q) => get('/payroll/rules', q),
  approveRule: (id) => post(`/payroll/rules/${id}/approve`),
  createRule: (b) => post('/payroll/rules', b),
  components: () => get('/payroll/components'),
  createComponent: (b) => post('/payroll/components', b),
  updateComponent: (code, b) => patch(`/payroll/components/${code}`, b),
  sstSplit: () => get('/payroll/sst-split'),
  enableSstSplit: () => post('/payroll/sst-split'),
  structures: () => get('/payroll/structures'),
  createStructure: (b) => post('/payroll/structures', b),
  addVersion: (id, components) => post(`/payroll/structures/${id}/versions`, { components }),
  updateStructure: (id, b) => patch(`/payroll/structures/${id}`, b),
  assignments: (employeeId) => get('/payroll/assignments', { employeeId }),
  assign: (b) => post('/payroll/assignments', b),
  assignmentHistory: (employeeId) => get('/payroll/assignments/history', { employeeId }),
  declaration: (fiscalYearStart, employeeId) => get('/payroll/declarations', { fiscalYearStart, employeeId }),
  saveDeclaration: (b) => put('/payroll/declarations', b),
  verifyDeclaration: (employeeId, fiscalYearStart, decision, reason) =>
    post(`/payroll/declarations/${employeeId}/verify`, { fiscalYearStart, decision, ...(reason ? { reason } : {}) }),
  medicalExpenses: (fy, employeeId) => get('/payroll/medical-expenses', { fy, employeeId }),
  addMedicalExpense: (b) => post('/payroll/medical-expenses', b),
  deleteMedicalExpense: (id) => del(`/payroll/medical-expenses/${id}`),
  setMedicalCreditOpening: (b) => put('/payroll/medical-credit-opening', b),
  medicalCreditReport: (fy) => get('/payroll/reports/medical-credit', { fy }),
  donations: (fy, employeeId) => get('/payroll/donations', { fy, employeeId }),
  addDonation: (b) => post('/payroll/donations', b),
  decideDonation: (id, b) => patch(`/payroll/donations/${id}`, b),
  myDonations: (fy) => get('/me/donations', { fy }),
  requestDonation: (b) => post('/me/donations', b),
  withdrawDonation: (id) => del(`/me/donations/${id}`),
  loans: (employeeId) => get('/payroll/loans', { employeeId }),
  createLoan: (b) => post('/payroll/loans', b),
  updateLoan: (id, b) => patch(`/payroll/loans/${id}`, b),
  /** Rigo's Accounts & Tax of an employee (PS-13); blank flags are null. */
  accountsTax: (employeeId) => get(`/payroll/employees/${employeeId}/accounts-tax`),
  saveAccountsTax: (employeeId, b) => put(`/payroll/employees/${employeeId}/accounts-tax`, b),
  /** Children's education fees (PP-4): entries (Rigo's states), summary with the eligible deduction, children. */
  educationFees: (params) => get('/payroll/education-fees', params),
  educationFeeSummary: (fy) => get('/payroll/education-fees/summary', { fy }),
  educationFeeChildren: (employeeId) => get('/payroll/education-fees/children', { employeeId }),
  assignEducationFee: (b) => post('/payroll/education-fees', b),
  updateEducationFee: (id, b) => patch(`/payroll/education-fees/${id}`, b),
  cancelEducationFee: (id) => del(`/payroll/education-fees/${id}`),
  myEducationFees: (fy) => get('/me/education-fees', { fy }),
  submitEducationFee: (b) => post('/me/education-fees', b),
  cancelMyEducationFee: (id) => del(`/me/education-fees/${id}`),
  /** Additional SSF (PP-3): SSF contributors with Basic, 11%, additional amount and total; has 'yes' | 'no'. */
  ssfAdditional: (params) => get('/payroll/ssf-additional', params),
  setSsfAdditional: (b) => post('/payroll/ssf-additional', b),
  updateSsfAdditional: (id, b) => patch(`/payroll/ssf-additional/${id}`, b),
  stopSsfAdditional: (id) => del(`/payroll/ssf-additional/${id}`),
  ssfAdditionalCsv: (params) => download(`/payroll/ssf-additional.csv${qs(params ?? {})}`, 'additional-ssf.csv'),
  runReview: (id, params) => get(`/payroll/runs/${id}/payslips`, params),
  runReviewCsv: (id, params, filename) => download(`/payroll/runs/${id}/payslips${qs({ ...params, format: 'csv' })}`, filename),
  runCalculation: (id, payslipId) => get(`/payroll/runs/${id}/payslips/${payslipId}/calculation`),
  inputsGrid: (id, codes) => get(`/payroll/runs/${id}/inputs/grid`, codes ? { codes } : undefined),
  setInputCells: (id, cells) => put(`/payroll/runs/${id}/inputs/cells`, { cells }),
  importInputs: (id, file, dryRun) => {
    const form = new FormData();
    form.append('file', file);
    form.append('dryRun', dryRun ? 'true' : 'false');
    return post(`/payroll/runs/${id}/inputs/import`, form);
  },
  inputsTemplate: (id, codes) => download(`/payroll/runs/${id}/inputs/template${qs({ codes })}`, 'pay-run-inputs.csv'),
  clearInputHead: (id, code) => del(`/payroll/runs/${id}/inputs${qs({ code })}`),
  runAbsence: (id, state) => get(`/payroll/runs/${id}/absence`, { state }),
  runAbsenceDays: (id, employeeId) => get(`/payroll/runs/${id}/absence/${employeeId}`),
  runOvertime: (id, state) => get(`/payroll/runs/${id}/overtime`, { state }),
  runSummary: (id) => get(`/payroll/runs/${id}/summary`),
  runSteps: (id) => get(`/payroll/runs/${id}/steps`),
  signRunStep: (id, step) => post(`/payroll/runs/${id}/steps/${step}/done`),
  reopenRunStep: (id, step) => del(`/payroll/runs/${id}/steps/${step}/done`),
  unpublishRun: (id, reason) => post(`/payroll/runs/${id}/unpublish`, { reason }),
  /** An add-on's name, note, "Show this add-on in payslip" and tax choice, before lock (PP-15). */
  updateAddOn: (id, b) => patch(`/payroll/runs/${id}/add-on`, b),
  childEducation: () => get('/payroll/child-education'),
  saveChildEducation: (b) => put('/payroll/child-education', b),
  childEducationEligible: (fy) => get('/payroll/child-education/eligible', fy ? { fy } : {}),
  runPayslipsMail: (id, params) => get(`/payroll/runs/${id}/payslips/email`, params),
  emailPayslips: (id, body) => post(`/payroll/runs/${id}/payslips/email`, body),
  runPayslipsFile: (id, params) => download(`/payroll/runs/${id}/payslips.html${qs(params ?? {})}`, 'payslips.html'),
  importSsfAdditional: (csv) => post('/payroll/ssf-additional/import', { csv }),
  /** The signed-in employee's additional SSF and requests; a request starts, changes or stops it (amount 0). */
  mySsfRequests: () => get('/me/ssf-requests'),
  requestSsfAdditional: (b) => post('/me/ssf-requests', b),
  periods: () => get('/payroll/periods'),
  /** A projected BS month needs projectedOverride {reason} (audited); without it the server answers 409. */
  createPeriod: (bsYear, bsMonth, projectedOverride) =>
    post('/payroll/periods', projectedOverride ? { bsYear, bsMonth, projectedOverride } : { bsYear, bsMonth }),
  /** The month "Start next month" opens: {bsYear, bsMonth, label, ready, reason, runId?, first?}. */
  nextPeriod: () => get('/payroll/periods/next'),
  runs: () => get('/payroll/runs'),
  createRun: (b) => post('/payroll/runs', b),
  bonusRun: (b) => post('/payroll/runs/bonus', b),
  run: (id) => get(`/payroll/runs/${id}`),
  preflight: (id) => post(`/payroll/runs/${id}/preflight`),
  /** Year-end leave encashment waiting for the run's people; a regular run pays it when included (LV-3). */
  runLeaveEncashment: (id) => get(`/payroll/runs/${id}/leave-encashment`),
  setRunLeaveEncashment: (id, include) => post(`/payroll/runs/${id}/leave-encashment`, { include }),
  /** The period's pay changes: {approved, pending, changedSinceCalculation} (Rigo's "Pay Change" step). */
  payEvents: (id) => get(`/payroll/runs/${id}/pay-events`),
  // cutoff: RigoHR's "Check for ABS / UPL till" (AT-4); without it the whole period locks.
  lockAttendance: (id, cutoff) => post(`/payroll/runs/${id}/lock-attendance`, cutoff ? { cutoff } : undefined),
  attendanceGrid: (id, q) => get(`/payroll/runs/${id}/attendance-grid`, q),
  attendanceGridCsv: (id) => download(`/payroll/runs/${id}/attendance-grid?format=csv`, `salary-attendance-${id}.csv`),
  reopenAttendance: (id, employeeId, reason) => post(`/payroll/runs/${id}/attendance/${employeeId}/reopen`, { reason }),
  missingDays: (id) => post(`/payroll/runs/${id}/missing-days`),
  inputs: (id) => get(`/payroll/runs/${id}/inputs`),
  addInputs: (id, inputs) => post(`/payroll/runs/${id}/inputs`, { inputs }),
  deemedImport: (id, csv) => post(`/payroll/runs/${id}/deemed-import`, { csv }),
  inputHeads: (id, employeeId) => get(`/payroll/runs/${id}/input-heads`, { employeeId }),
  runTax: (id) => get(`/payroll/runs/${id}/tax`),
  removeTaxAdjustments: (id) => del(`/payroll/runs/${id}/tax-adjustments`),
  updateInput: (id, inputId, b) => patch(`/payroll/runs/${id}/inputs/${inputId}`, b),
  deleteInput: (id, inputId) => del(`/payroll/runs/${id}/inputs/${inputId}`),
  reject: (id, reason) => post(`/payroll/runs/${id}/reject`, { reason }),
  reopen: (id, reason) => post(`/payroll/runs/${id}/reopen`, { reason }),
  cancel: (id, reason) => post(`/payroll/runs/${id}/cancel`, { reason }),
  markDisbursed: (id, reference) => post(`/payroll/runs/${id}/mark-disbursed`, reference ? { reference } : {}),
  markFiled: (id, reference) => post(`/payroll/runs/${id}/mark-filed`, reference ? { reference } : {}),
  noShift: (bsYear, bsMonth) => get('/payroll/reports/no-shift', { bsYear, bsMonth }),
  noShiftCsv: (bsYear, bsMonth) =>
    download(
      `/payroll/reports/no-shift?bsYear=${bsYear}&bsMonth=${bsMonth}&format=csv`,
      `no-shift-${bsYear}-${String(bsMonth).padStart(2, '0')}.csv`,
    ),
  compute: (id, overrideReason) => post(`/payroll/runs/${id}/compute`, overrideReason ? { overrideReason } : {}),
  review: (id, notes) => post(`/payroll/runs/${id}/review`, { notes }),
  approve: (id) => post(`/payroll/runs/${id}/approve`),
  lock: (id) => post(`/payroll/runs/${id}/lock`),
  publish: (id) => post(`/payroll/runs/${id}/publish`),
  ssfSheet: (id) => download(`/payroll/runs/${id}/ssf-sheet.csv`, `ssf-${id}.csv`),
  salarySheet: (id) => get(`/payroll/runs/${id}/salary-sheet`),
  salarySheetCsv: (id, filename) => download(`/payroll/runs/${id}/salary-sheet?format=csv`, filename),
  payslips: (q) => get('/payroll/payslips', q),
  payslip: (id) => get(`/payroll/payslips/${id}`),
};

export const biometrics = {
  transparency: () => get('/biometrics/transparency'),
  consents: (employeeId) => get('/biometrics/consent', { employeeId }),
  consent: (b) => post('/biometrics/consent', b),
  revoke: (id) => post(`/biometrics/consent/${id}/revoke`),
  /** The signed paper consent form (HR and the employee); open it in a new tab. */
  consentFormUrl: (id) => `/api/v1/biometrics/consent/${id}/form`,
  templates: (employeeId) => get('/biometrics/templates', { employeeId }),
  shred: (id) => post(`/biometrics/templates/${id}/shred`),
  shredAll: (employeeId) => post(`/biometrics/employees/${employeeId}/shred-all`),
  dsar: (employeeId) => download(`/biometrics/dsar?employeeId=${employeeId}`, `my-data-${employeeId}.json`),
};
