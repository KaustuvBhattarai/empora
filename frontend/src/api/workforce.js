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
  patterns: () => get('/workforce/shift-patterns'),
  createPattern: (b) => post('/workforce/shift-patterns', b),
  updatePattern: (id, b) => patch(`/workforce/shift-patterns/${id}`, b),
  deletePattern: (id) => del(`/workforce/shift-patterns/${id}`),
  crews: () => get('/workforce/crews'),
  createCrew: (b) => post('/workforce/crews', b),
  updateCrew: (id, b) => patch(`/workforce/crews/${id}`, b),
  deleteCrew: (id) => del(`/workforce/crews/${id}`),
  crewMembers: (id) => get(`/workforce/crews/${id}/members`),
  addCrewMembers: (id, employeeIds, from) => post(`/workforce/crews/${id}/members`, { employeeIds, from }),
  removeCrewMembers: (id, employeeIds, from) => post(`/workforce/crews/${id}/members/remove`, { employeeIds, from }),
  applyRotation: (b) => post('/workforce/rotations/apply', b),
  workingTime: (q) => get('/workforce/working-time', q),
  allowanceRules: () => get('/workforce/allowance-rules'),
  createAllowanceRule: (b) => post('/workforce/allowance-rules', b),
  endAllowanceRule: (id, to) => post(`/workforce/allowance-rules/${id}/end`, { to }),
  deleteAllowanceRule: (id) => del(`/workforce/allowance-rules/${id}`),
  allowanceTypes: (q) => get('/workforce/allowance-types', q),
  createAllowanceType: (b) => post('/workforce/allowance-types', b),
  saveAllowanceType: (id, b) => put(`/workforce/allowance-types/${id}`, b),
  archiveAllowanceType: (id, archived) => post(`/workforce/allowance-types/${id}/archive`, { archived }),
  deleteAllowanceType: (id) => del(`/workforce/allowance-types/${id}`),
  assignAllowance: (b) => post('/workforce/allowance-requests', b),
  myAllowanceRequests: (q) => get('/me/allowance-requests', q),
  requestAllowance: (b) => post('/me/allowance-requests', b),
  cancelAllowanceRequest: (id) => post(`/me/allowance-requests/${id}/cancel`),
  costCentreTotals: (runId) => get('/workforce/cost-centre-totals', { runId }),
  shopFloor: (employeeId) => get(`/workforce/employees/${employeeId}/shop-floor`),
  issueKioskPin: (employeeId) => post(`/workforce/employees/${employeeId}/kiosk-pin`),
  issueBadge: (employeeId) => post(`/workforce/employees/${employeeId}/badge`),
  revokeBadge: (employeeId) => del(`/workforce/employees/${employeeId}/badge`),
  issueSignInPin: (employeeId) => post(`/workforce/employees/${employeeId}/sign-in-pin`),
  removeSignInPin: (employeeId) => del(`/workforce/employees/${employeeId}/sign-in-pin`),
  setDevicePin: (employeeId, b) => put(`/workforce/employees/${employeeId}/device-pin`, b),
  endDevicePin: (employeeId, b) => post(`/workforce/employees/${employeeId}/device-pin/end`, b),
};

export const ENGAGEMENT_LABEL = { direct: 'Direct', contract_labour: 'Contract labour', direct_contract: 'Contract worker, paid by us' };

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
