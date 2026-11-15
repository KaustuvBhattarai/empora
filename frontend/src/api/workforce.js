import { del, get, patch, post, put } from './client';

/** Industrial workforce baseline: cost centres, worker categories, labour suppliers, placements, rotations. */
export const workforce = {
  costCentres: () => get('/workforce/cost-centres'),
  createCostCentre: (b) => post('/workforce/cost-centres', b),
  updateCostCentre: (id, b) => patch(`/workforce/cost-centres/${id}`, b),
  deleteCostCentre: (id) => del(`/workforce/cost-centres/${id}`),
  placement: (employeeId) => get(`/workforce/employees/${employeeId}/placement`),
  setPlacement: (employeeId, b) => put(`/workforce/employees/${employeeId}/placement`, b),
  categories: () => get('/workforce/worker-categories'),
  createCategory: (b) => post('/workforce/worker-categories', b),
  addStarterCategories: () => post('/workforce/worker-categories/starter', {}),
  updateCategory: (id, b) => patch(`/workforce/worker-categories/${id}`, b),
  deleteCategory: (id) => del(`/workforce/worker-categories/${id}`),
  contractors: () => get('/workforce/contractors'),
  createContractor: (b) => post('/workforce/contractors', b),
  updateContractor: (id, b) => patch(`/workforce/contractors/${id}`, b),
  deleteContractor: (id) => del(`/workforce/contractors/${id}`),
  headcount: (date) => get('/workforce/headcount', date ? { date } : {}),
};

export const ENGAGEMENT_LABEL = { direct: 'Direct', contract_labour: 'Contract labour' };

export const LICENCE_STATE = {
  valid: { label: 'Valid', tone: 'success' },
  expiring: { label: 'Expiring soon', tone: 'warning' },
  expired: { label: 'Expired', tone: 'danger' },
  not_yet: { label: 'Not yet valid', tone: 'warning' },
  unknown: { label: 'Not recorded', tone: 'neutral' },
};

export const UNIT_KINDS = [
  { value: 'department', label: 'Department' },
  { value: 'section', label: 'Section' },
  { value: 'line', label: 'Line' },
  { value: 'cell', label: 'Cell' },
  { value: 'team', label: 'Team' },
];

export const UNIT_KIND_LABEL = Object.fromEntries(UNIT_KINDS.map((k) => [k.value, k.label.toLowerCase()]));
