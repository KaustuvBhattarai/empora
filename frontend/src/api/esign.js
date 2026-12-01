import { api, del, get, post, put } from './client';

/** E-signatures: HR sends PDFs to employees, who sign them in the app (/api/v1/esign). */
export const esign = {
  summary: () => get('/esign/summary'),
  list: (q) => get('/esign/requests', q),
  get: (id) => get(`/esign/requests/${id}`),
  create: (b) => post('/esign/requests', b),
  update: (id, b) => put(`/esign/requests/${id}`, b),
  send: (id) => post(`/esign/requests/${id}/send`),
  remind: (id) => post(`/esign/requests/${id}/remind`),
  void: (id, reason) => post(`/esign/requests/${id}/void`, { reason }),
  events: (id) => get(`/esign/requests/${id}/events`),
  verify: (id) => get(`/esign/requests/${id}/verify`),
  uploadPages: (fileId) => get(`/esign/uploads/${fileId}/pages`),

  // Write a document from a sample instead of uploading a PDF (components/esign/DocumentWorkspace).
  samples: () => get('/esign/samples'),
  sample: (id) => get(`/esign/samples/${id}`),
  composeSetup: () => get('/esign/compose/setup'),
  /** The document as it will be signed: {blob (PDF), headers (X-Missing-Details)}. `signal` cancels a stale one. */
  composePreview: (b, signal) => api('POST', '/esign/compose/preview', b, { blob: true, signal }),
  /** The finished PDF as an upload: {file, pages, places}. */
  compose: (b) => post('/esign/compose', b),

  mine: () => get('/esign/mine'),
  mySignature: () => get('/esign/my-signature'),
  saveMySignature: (signature) => put('/esign/my-signature', { signature }),
  deleteMySignature: () => del('/esign/my-signature'),
  viewed: (id) => post(`/esign/requests/${id}/viewed`),
  sign: (id, b) => post(`/esign/requests/${id}/sign`, b),
  decline: (id, reason) => post(`/esign/requests/${id}/decline`, { reason }),

  originalUrl: (id, download = false) => `/api/v1/esign/requests/${id}/original${download ? '?download=1' : ''}`,
  signedUrl: (id, download = false) => `/api/v1/esign/requests/${id}/signed${download ? '?download=1' : ''}`,
  /** An upload not attached yet (the draft's PDF before the request exists). */
  uploadUrl: (fileId) => `/api/v1/files/${fileId}`,
};

/** Request statuses, in the tones of components/StatusBadge. */
export const STATUS = {
  draft: { label: 'Draft', tone: 'neutral' },
  sent: { label: 'Out for signing', tone: 'info' },
  completed: { label: 'Completed', tone: 'success' },
  declined: { label: 'Declined', tone: 'danger' },
  voided: { label: 'Voided', tone: 'neutral' },
};

export const SIGNER_STATUS = {
  pending: { label: 'Waiting', tone: 'warning' },
  signed: { label: 'Signed', tone: 'success' },
  declined: { label: 'Declined', tone: 'danger' },
};

/** Box colours per signer, in order. */
export const SIGNER_COLORS = ['#2563eb', '#db2777', '#d97706', '#059669', '#7c3aed', '#0891b2', '#dc2626', '#4d7c0f'];
