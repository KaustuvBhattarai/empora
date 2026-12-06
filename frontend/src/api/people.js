import { del, download, get, patch, post, put, qs } from './client';

/** People and core HR: structure, directory, org chart, profile sections, career events, change requests. */

export const SECTION_LABEL = {
  personal: 'Personal details',
  contact: 'Contact and address',
  bank: 'Bank account',
  ids: 'ID documents',
  tax: 'Income tax',
  retirement: 'Retirement fund',
  emergency: 'Emergency contacts',
  family: 'Family and nominees',
  education: 'Education',
  experience: 'Previous employment',
  skills: 'Skills and languages',
  health: 'Health',
  ethnicity: 'Ethnicity',
  references: 'References',
  seminars: 'Seminars',
  publications: 'Publications',
  activities: 'Extra activities',
  awards: 'Awards',
};

export const avatarUrl = (employeeId) => `/api/v1/people/${employeeId}/avatar`;
export const proofUrl = (requestId) => `/api/v1/people/change-requests/${requestId}/proof`;
export const headLetterUrl = (headId) => `/api/v1/people/heads/${headId}/file`;
/** A file on an education, skill or award record (CH-11). */
export const recordFileUrl = (employeeId, fileId) => `/api/v1/people/${employeeId}/record-files/${fileId}`;

export const people = {
  directory: (q = {}) => get('/people/directory', q),
  // CH-16: ?view=direct|branch|department|proxied&q= (proxied: CH-15)
  myTeam: (q = {}) => get('/people/my-team', q),
  // CH-7 Managers and reporting (HR): ?tab=with|without|managers&q=&branchId=&orgUnitId=&managerId=
  reporting: (q = {}) => get('/people/reporting', q),
  reportingBulk: (b) => post('/people/reporting/bulk', b),
  reportingReplace: (b) => post('/people/reporting/replace', b),
  reportingUpload: (b) => post('/people/reporting/upload', b),
  // CH-15 Access authority (HR): who can file requests for a person; GET /me/proxied: whom I file for.
  proxies: (employeeId) => get(`/people/${employeeId}/proxies`),
  addProxy: (employeeId, b) => post(`/people/${employeeId}/proxies`, b),
  removeProxy: (employeeId, proxyId) => del(`/people/${employeeId}/proxies/${proxyId}`),
  proxied: () => get('/me/proxied'),
  summary: () => get('/people/summary'),
  orgChart: () => get('/people/org-chart'),
  orgChartAround: (id) => get(`/people/org-chart?rootId=${encodeURIComponent(id)}`),
  card: (id) => get(`/people/${id}/card`),

  structure: () => get('/people/structure'),
  // Nepal's provinces, districts and local bodies for address forms (CH-10).
  nepalDivisions: () => get('/reference/nepal-divisions'),
  // The events and reasons catalogue (AD-13).
  eventTypes: () => get('/people/event-types'),
  updateEventType: (kind, b) => put(`/people/event-types/${kind}`, b),
  eventReasons: (q = {}) => get('/people/event-reasons', q),
  createEventReason: (b) => post('/people/event-reasons', b),
  updateEventReason: (id, b) => patch(`/people/event-reasons/${id}`, b),
  deleteEventReason: (id) => del(`/people/event-reasons/${id}`),
  importEventReasons: (csv, dryRun) => post('/people/event-reasons/import', { csv, dryRun }),
  // Levels, units and locations as managed lists (CH-3): list = 'levels' | 'business-units' | 'locations'.
  listItems: (list) => get(`/people/structure/${list}`),
  createListItem: (list, b) => post(`/people/structure/${list}`, b),
  updateListItem: (list, id, b) => patch(`/people/structure/${list}/${id}`, b),
  createBranch: (b) => post('/people/structure/branches', b),
  updateBranch: (id, b) => patch(`/people/structure/branches/${id}`, b),
  deleteBranch: (id) => del(`/people/structure/branches/${id}`),
  createUnit: (b) => post('/people/structure/units', b),
  updateUnit: (id, b) => patch(`/people/structure/units/${id}`, b),
  deleteUnit: (id) => del(`/people/structure/units/${id}`),
  createDesignation: (b) => post('/people/structure/designations', b),
  updateDesignation: (id, b) => patch(`/people/structure/designations/${id}`, b),
  deleteDesignation: (id) => del(`/people/structure/designations/${id}`),
  // Job descriptions by version (CH-19).
  jds: (designationId) => get(`/people/structure/designations/${designationId}/jds`),
  createJd: (designationId, b) => post(`/people/structure/designations/${designationId}/jds`, b),
  updateJd: (designationId, id, b) => patch(`/people/structure/designations/${designationId}/jds/${id}`, b),
  publishJd: (designationId, id, b = {}) => post(`/people/structure/designations/${designationId}/jds/${id}/publish`, b),
  deleteJd: (designationId, id) => del(`/people/structure/designations/${designationId}/jds/${id}`),
  // The record's job view and additional responsibilities (CH-19).
  job: (employeeId) => get(`/people/${employeeId}/job`),
  addResponsibility: (employeeId, b) => post(`/people/${employeeId}/responsibilities`, b),
  updateResponsibility: (employeeId, id, b) => patch(`/people/${employeeId}/responsibilities/${id}`, b),
  sendResponsibility: (employeeId, id) => post(`/people/${employeeId}/responsibilities/${id}/send`),
  deleteResponsibility: (employeeId, id) => del(`/people/${employeeId}/responsibilities/${id}`),
  // Branch manager and department head appointments (CH-8).
  heads: (q = {}) => get('/people/heads', q),
  createHead: (b) => post('/people/heads', b),
  updateHead: (id, b) => patch(`/people/heads/${id}`, b),
  withdrawHead: (id) => del(`/people/heads/${id}`),
  completeHead: (id, b) => post(`/people/heads/${id}/complete`, b),

  policy: () => get('/people/policy'),
  setPolicy: (p) => put('/people/policy', p),

  profile: (id, reveal = false) => get(`/people/${id}/profile`, reveal ? { reveal: '1' } : undefined),
  saveSection: (id, section, value) => put(`/people/${id}/profile/${section}`, value),
  history: (id) => get(`/people/${id}/history`),
  career: (id) => get(`/people/${id}/career`),
  recordCareer: (id, b) => post(`/people/${id}/career`, b),
  cancelCareer: (id, eventId) => post(`/people/${id}/career/${eventId}/cancel`),
  // The employee events register (EV-9): every employee's events and waiting changes, its CSV and an event's document.
  events: (q = {}) => get('/people/events', q),
  eventsCsv: (q = {}, filename = 'employee-events.csv') =>
    download(`/people/events.csv${qs({ ...q, page: undefined, pageSize: undefined })}`, filename),
  eventFileUrl: (id) => `/api/v1/people/events/${id}/file`,
  // Mass events (EV-16): drafts and submitted batches, one batch, the CSV template and upload, submit and cancel.
  careerBatches: (status) => get('/people/career-batches', status ? { status } : undefined),
  careerBatch: (id) => get(`/people/career-batches/${id}`),
  createCareerBatch: (b) => post('/people/career-batches', b),
  saveCareerBatch: (id, b) => put(`/people/career-batches/${id}`, b),
  submitCareerBatch: (id) => post(`/people/career-batches/${id}/submit`),
  cancelCareerBatch: (id, note) => post(`/people/career-batches/${id}/cancel`, note ? { note } : {}),
  uploadCareerBatchRows: (id, csv) => post(`/people/career-batches/${id}/rows.csv`, { csv }),
  careerBatchTemplate: (kind) => download(`/people/career-batches/template.csv${qs({ kind })}`, `mass-event-${kind}.csv`),

  requestChange: (b) => post('/people/me/change-requests', b),
  myRequests: () => get('/people/me/change-requests'),
  cancelRequest: (id) => post(`/people/me/change-requests/${id}/cancel`),
  // The register (EV-8): a status, General or Critical, filters and a page; a plain status string still works.
  requests: (q = 'pending') => get('/people/change-requests', typeof q === 'string' ? { status: q } : q),
  // Every recorded change of every employee's record, with the same filters, and its CSV.
  fieldHistory: (q = {}) => get('/people/field-history', q),
  fieldHistoryCsv: (q = {}, filename = 'change-history.csv') =>
    download(`/people/field-history.csv${qs({ ...q, page: undefined, pageSize: undefined })}`, filename),
  // Employee record reports (RP-18): education, experience and references on file; kind = 'education' | 'experience' | 'references'.
  recordReport: (kind, q = {}) => get(`/people/record-reports/${kind}`, q),
  recordReportCsv: (kind, q = {}, filename) =>
    download(`/people/record-reports/${kind}.csv${qs({ ...q, page: undefined, pageSize: undefined })}`, filename),
  request: (id, reveal = false) => get(`/people/change-requests/${id}`, reveal ? { reveal: '1' } : undefined),

  setMyAvatar: (fileId) => post('/people/me/avatar', { fileId }),
  removeMyAvatar: () => del('/people/me/avatar'),
  setAvatar: (id, fileId) => post(`/people/${id}/avatar`, { fileId }),
  removeAvatar: (id) => del(`/people/${id}/avatar`),
};

/** Self-onboarding (people/onboarding.py): the employee's steps, and HR's settings, list, reminders and waivers. */
export const onboarding = {
  mine: () => get('/people/me/onboarding'),
  saveStep: (section, value) => put(`/people/me/onboarding/draft/${section}`, value),
  savePhoto: (fileId) => post('/people/me/onboarding/photo', { fileId }),
  submit: () => post('/people/me/onboarding/submit'),
  policy: () => get('/people/onboarding/policy'),
  savePolicy: (b) => put('/people/onboarding/policy', b),
  list: (show = 'open') => get(`/people/onboarding?show=${encodeURIComponent(show)}`),
  remind: (employeeIds) => post('/people/onboarding/remind', { employeeIds }),
  ask: (employeeIds) => post('/people/onboarding/ask', { employeeIds }),
  waive: (employeeId, body) => post(`/people/onboarding/${employeeId}/waive`, body),
};
