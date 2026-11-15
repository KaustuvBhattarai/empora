import { del, get, patch, post, put } from './client';

/** Industrial workforce baseline: cost centres, worker categories, labour suppliers, placements, rotations. */
export const workforce = {
  costCentres: () => get('/workforce/cost-centres'),
  createCostCentre: (b) => post('/workforce/cost-centres', b),
  updateCostCentre: (id, b) => patch(`/workforce/cost-centres/${id}`, b),
  deleteCostCentre: (id) => del(`/workforce/cost-centres/${id}`),
  placement: (employeeId) => get(`/workforce/employees/${employeeId}/placement`),
  setPlacement: (employeeId, b) => put(`/workforce/employees/${employeeId}/placement`, b),
};

export const UNIT_KINDS = [
  { value: 'department', label: 'Department' },
  { value: 'section', label: 'Section' },
  { value: 'line', label: 'Line' },
  { value: 'cell', label: 'Cell' },
  { value: 'team', label: 'Team' },
];

export const UNIT_KIND_LABEL = Object.fromEntries(UNIT_KINDS.map((k) => [k.value, k.label.toLowerCase()]));
