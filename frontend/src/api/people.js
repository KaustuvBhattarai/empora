import { del, download, get, patch, post, put, qs } from './client';

/** People and core HR: structure, directory, org chart, profile sections, career events, change requests. */

export const SECTION_LABEL = {
  personal: 'Personal details',
  contact: 'Contact and address',
  bank: 'Bank account',
  ids: 'ID documents',
  emergency: 'Emergency contacts',
  family: 'Family and nominees',
  education: 'Education',
  experience: 'Previous employment',
  skills: 'Skills and languages',
};

export const avatarUrl = (employeeId) => `/api/v1/people/${employeeId}/avatar`;
export const proofUrl = (requestId) => `/api/v1/people/change-requests/${requestId}/proof`;

export const people = {
  directory: (q = {}) => get('/people/directory', q),
  summary: () => get('/people/summary'),
  orgChart: () => get('/people/org-chart'),
  card: (id) => get(`/people/${id}/card`),

  structure: () => get('/people/structure'),
  createBranch: (b) => post('/people/structure/branches', b),
  updateBranch: (id, b) => patch(`/people/structure/branches/${id}`, b),
  deleteBranch: (id) => del(`/people/structure/branches/${id}`),
  createUnit: (b) => post('/people/structure/units', b),
  updateUnit: (id, b) => patch(`/people/structure/units/${id}`, b),
  deleteUnit: (id) => del(`/people/structure/units/${id}`),
  createDesignation: (b) => post('/people/structure/designations', b),
  updateDesignation: (id, b) => patch(`/people/structure/designations/${id}`, b),
  deleteDesignation: (id) => del(`/people/structure/designations/${id}`),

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
  request: (id, reveal = false) => get(`/people/change-requests/${id}`, reveal ? { reveal: '1' } : undefined),

  setMyAvatar: (fileId) => post('/people/me/avatar', { fileId }),
  removeMyAvatar: () => del('/people/me/avatar'),
  setAvatar: (id, fileId) => post(`/people/${id}/avatar`, { fileId }),
  removeAvatar: (id) => del(`/people/${id}/avatar`),
};
