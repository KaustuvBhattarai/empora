import { del, get, patch, post, put } from './client';

export const documents = {
  categories: () => get('/documents/categories'),
  createCategory: (b) => post('/documents/categories', b),
  updateCategory: (id, b) => patch(`/documents/categories/${id}`, b),

  mine: () => get('/documents/mine'),
  forEmployee: (employeeId, history = false) => get(`/documents/employee/${employeeId}`, history ? { history: 1 } : {}),
  queue: (days = 30) => get('/documents/queue', { days }),
  add: (employeeId, b) => post(`/documents/employee/${employeeId}`, b),
  verify: (id, decision, reason) => post(`/documents/${id}/verify`, reason ? { decision, reason } : { decision }),
  update: (id, b) => patch(`/documents/${id}`, b),
  remove: (id) => del(`/documents/${id}`),
  fileUrl: (id, download = false) => `/api/v1/documents/${id}/file${download ? '?download=1' : ''}`,

  // Professional licences and their register (CH-12).
  licenceTypes: () => get('/documents/licence-types'),
  createLicenceType: (b) => post('/documents/licence-types', b),
  updateLicenceType: (id, b) => patch(`/documents/licence-types/${id}`, b),
  licences: (q) => get('/documents/licences', q),
  createLicence: (b) => post('/documents/licences', b),
  updateLicence: (id, b) => patch(`/documents/licences/${id}`, b),
  removeLicence: (id) => del(`/documents/licences/${id}`),

  placeholders: () => get('/documents/placeholders'),
  letterSettings: () => get('/documents/letter-settings'),
  saveLetterSettings: (b) => put('/documents/letter-settings', b),
  customPlaceholders: () => get('/documents/custom-placeholders'),
  saveCustomPlaceholders: (items) => put('/documents/custom-placeholders', { items }),
  templates: () => get('/documents/templates'),
  createTemplate: (b) => post('/documents/templates', b),
  updateTemplate: (id, b) => patch(`/documents/templates/${id}`, b),
  preview: (b) => post('/documents/templates/preview', b),

  issue: (b) => post('/documents/letters', b),
  letters: (q) => get('/documents/letters', q),
  letterUrl: (id) => `/api/v1/documents/letters/${id}/html`,
  voidLetter: (id, reason) => post(`/documents/letters/${id}/void`, { reason }),
  // The event letter queue (EV-17).
  eventLetters: (q) => get('/documents/event-letters', q),
  issueEventLetter: (eventId, b) => post(`/documents/event-letters/${eventId}/issue`, b),
  markEventLettersProcessed: (ids) => post('/documents/event-letters/mark-processed', { ids }),

  requestLetter: (b) => post('/documents/letter-requests', b),
  requests: (q) => get('/documents/letter-requests', q),
  cancelRequest: (id) => post(`/documents/letter-requests/${id}/cancel`),

  // Organization resources: `filters` are stage, categoryId, accessGroupId and onboarding ('1').
  policies: (archived = false, filters = {}) => get('/documents/policies', { ...(archived ? { archived: 1 } : {}), ...filters }),
  policy: (id) => get(`/documents/policies/${id}`),
  publishPolicy: (b) => post('/documents/policies', b),
  updatePolicy: (id, b) => patch(`/documents/policies/${id}`, b),
  resourceLists: () => get('/documents/resources/lists'),
  addResourceItem: (kind, b) => post(`/documents/resources/${kind}`, b),
  updateResourceItem: (kind, id, b) => patch(`/documents/resources/${kind}/${id}`, b),
  deleteResourceItem: (kind, id) => del(`/documents/resources/${kind}/${id}`),
  policyUrl: (id) => `/api/v1/documents/policies/${id}/file`,
  acknowledge: (id) => post(`/documents/policies/${id}/acknowledge`),
  policyAcks: (id) => get(`/documents/policies/${id}/acks`),
  remindPolicy: (id) => post(`/documents/policies/${id}/remind`),
};

/** Date part of a timestamp in Nepal time, for showing as a BS date (lib/format). */
export { nptDateOf } from '../lib/format';

export function fileSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
