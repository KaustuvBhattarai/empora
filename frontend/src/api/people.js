import { del, get, patch, post, put } from './client';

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

  requestChange: (b) => post('/people/me/change-requests', b),
  myRequests: () => get('/people/me/change-requests'),
  cancelRequest: (id) => post(`/people/me/change-requests/${id}/cancel`),
  requests: (status = 'pending') => get('/people/change-requests', { status }),
  request: (id, reveal = false) => get(`/people/change-requests/${id}`, reveal ? { reveal: '1' } : undefined),

  setMyAvatar: (fileId) => post('/people/me/avatar', { fileId }),
  removeMyAvatar: () => del('/people/me/avatar'),
  setAvatar: (id, fileId) => post(`/people/${id}/avatar`, { fileId }),
  removeAvatar: (id) => del(`/people/${id}/avatar`),
};
