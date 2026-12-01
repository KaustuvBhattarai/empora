import { del, download, get, patch, post, put, qs } from './client';

/** Custom roles (AD-10): the rights catalogue, the built-in roles and the company's own roles with their holders. */
export const roles = {
  list: () => get('/roles'),
  create: (b) => post('/roles', b),
  update: (id, b) => patch(`/roles/${id}`, b),
  setRights: (id, rights) => put(`/roles/${id}/rights`, { rights }),
  assign: (id, userIds) => post(`/roles/${id}/assign`, { userIds }),
  unassign: (id, userIds) => post(`/roles/${id}/unassign`, { userIds }),
};

/** The company-wide change log (AD-8): stream = 'signins' | 'records' | 'settings'. */
export const changeLog = {
  list: (q) => get('/audit/changes', q),
  csv: (q, filename = 'change-log.csv') =>
    download(`/audit/changes${qs({ ...q, page: undefined, pageSize: undefined, format: 'csv' })}`, filename),
};

/** Job architecture (AD-11): job families, and removing a level nobody uses. */
export const jobArchitecture = {
  families: () => get('/people/structure/families'),
  createFamily: (b) => post('/people/structure/families', b),
  updateFamily: (id, b) => patch(`/people/structure/families/${id}`, b),
  deleteFamily: (id) => del(`/people/structure/families/${id}`),
  deleteLevel: (id) => del(`/people/structure/levels/${id}`),
};
