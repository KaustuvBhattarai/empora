import { del, get, patch, post } from './client';

/** The system access register (server: empora/lifecycle/access.py, EV-28). */
export const access = {
  systems: () => get('/access/systems'),
  addSystem: (b) => post('/access/systems', b),
  updateSystem: (id, b) => patch(`/access/systems/${id}`, b),
  deleteSystem: (id) => del(`/access/systems/${id}`),
  holders: (id) => get(`/access/systems/${id}/holders`),
  addRole: (systemId, b) => post(`/access/systems/${systemId}/roles`, b),
  updateRole: (id, b) => patch(`/access/roles/${id}`, b),
  deleteRole: (id) => del(`/access/roles/${id}`),
  addGroup: (b) => post('/access/groups', b),
  updateGroup: (id, b) => patch(`/access/groups/${id}`, b),
  deleteGroup: (id) => del(`/access/groups/${id}`),
  employee: (employeeId) => get(`/access/employees/${employeeId}`),
  revokeAll: (employeeId, b = {}) => post(`/access/employees/${employeeId}/revoke-all`, b),
  // q: status, systemId, employeeId.
  requests: (q = {}) => get('/access/requests', q),
  request: (b) => post('/access/requests', b),
  cancel: (id) => post(`/access/requests/${id}/cancel`),
  log: (q = {}) => get('/access/log', q),
};

export const ACCESS_STATUS = {
  pending: { tone: 'warning', label: 'Waiting' },
  approved: { tone: 'success', label: 'Approved' },
  rejected: { tone: 'danger', label: 'Rejected' },
  cancelled: { tone: 'neutral', label: 'Withdrawn' },
};
export const ACCESS_ACTION = { grant: 'Give access', revoke: 'Remove access' };
