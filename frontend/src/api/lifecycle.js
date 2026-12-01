import { del, download, get, patch, post, put, qs } from './client';

export const lifecycle = {
  policy: () => get('/lifecycle/settings'),
  savePolicy: (p) => put('/lifecycle/settings', p),
  templates: (kind) => get('/lifecycle/templates', { kind }),
  createTemplate: (b) => post('/lifecycle/templates', b),
  updateTemplate: (id, b) => put(`/lifecycle/templates/${id}`, b),
  cases: (q = {}) => get('/lifecycle/cases', q),
  startOnboarding: (b) => post('/lifecycle/cases', b),
  case: (id) => get(`/lifecycle/cases/${id}`),
  cancelCase: (id) => post(`/lifecycle/cases/${id}/cancel`),
  addTask: (caseId, b) => post(`/lifecycle/cases/${caseId}/tasks`, b),
  updateTask: (id, b) => patch(`/lifecycle/tasks/${id}`, b),
  comments: (taskId) => get(`/lifecycle/tasks/${taskId}/comments`),
  addComment: (taskId, body) => post(`/lifecycle/tasks/${taskId}/comments`, { body }),
  myTasks: () => get('/lifecycle/my-tasks'),
  employeeSummary: (id) => get(`/lifecycle/employees/${id}/summary`),
  probation: (within = 60) => get('/lifecycle/probation', { within }),
  submitReview: (b) => post('/lifecycle/probation/reviews', b),
  confirm: (employeeId, confirmedOn) => post('/lifecycle/probation/confirm', { employeeId, confirmedOn }),
  // The exits list (EV-10): a tab, filters and a page; the CSV takes the same filters without the page.
  exits: (q = {}) => get('/lifecycle/exits', q),
  exitsCsv: (q = {}, filename = 'exits.csv') =>
    download(`/lifecycle/exits.csv${qs({ ...q, page: undefined, pageSize: undefined })}`, filename),
  // The Record exit form's facts: join date, age, service and pay period, today and on the last working day.
  exitFacts: (employeeId, on) => get('/lifecycle/exits/facts', { employeeId, on }),
  myExits: () => get('/lifecycle/exits/mine'),
  resign: (b) => post('/lifecycle/exits/resign', b),
  recordExit: (b) => post('/lifecycle/exits', b),
  exit: (id) => get(`/lifecycle/exits/${id}`),
  updateExit: (id, b) => patch(`/lifecycle/exits/${id}`, b),
  withdraw: (id) => post(`/lifecycle/exits/${id}/withdraw`),
  cancelExit: (id, reason) => post(`/lifecycle/exits/${id}/cancel`, { reason }),
  completeExit: (id, skipOpenTasks = false) => post(`/lifecycle/exits/${id}/complete`, { skipOpenTasks }),
  // RigoHR's Re-Hire on a completed exit (EV-11): the form's starting placement, then the rehire itself.
  rehireForm: (id) => get(`/lifecycle/exits/${id}/rehire`),
  rehire: (id, b) => post(`/lifecycle/exits/${id}/rehire`, b),
  // The settlement review of an exit (EV-6): leave, loans and recoveries, pay heads, and its printable statement.
  settlement: (id) => get(`/lifecycle/exits/${id}/settlement`),
  saveSettlement: (id, b) => put(`/lifecycle/exits/${id}/settlement`, b),
  addSettlementLine: (id, b) => post(`/lifecycle/exits/${id}/settlement/lines`, b),
  deleteSettlementLine: (id, lineId) => del(`/lifecycle/exits/${id}/settlement/lines/${lineId}`),
  settlementStatementUrl: (id) => `/api/v1/lifecycle/exits/${id}/settlement/statement`,
  questions: () => get('/lifecycle/exit-questions'),
  saveQuestions: (questions) => put('/lifecycle/exit-questions', { questions }),
  interview: (exitId) => get(`/lifecycle/exits/${exitId}/interview`),
  submitInterview: (exitId, answers) => post(`/lifecycle/exits/${exitId}/interview`, { answers }),
  assetTypes: () => get('/lifecycle/asset-types'),
  createAssetType: (name) => post('/lifecycle/asset-types', { name }),
  assets: (q = {}) => get('/lifecycle/assets', q),
  myAssets: () => get('/lifecycle/assets/mine'),
  createAsset: (b) => post('/lifecycle/assets', b),
  updateAsset: (id, b) => patch(`/lifecycle/assets/${id}`, b),
  assetHistory: (id) => get(`/lifecycle/assets/${id}/history`),
  assignAsset: (id, b) => post(`/lifecycle/assets/${id}/assign`, b),
  returnAsset: (id, b) => post(`/lifecycle/assets/${id}/return`, b),
  assetsCsv: (q = {}) => download(`/lifecycle/assets.csv${qs(q)}`, 'assets.csv'),
  importAssets: (csv, { dryRun = false, dates = 'ad' } = {}) =>
    post(`/lifecycle/assets/import${qs({ ...(dryRun ? { dryRun: 'true' } : {}), dates })}`, { csv }),
  // Facilities and personal vehicles (HR only).
  facilities: (q = {}) => get('/lifecycle/facilities', q),
  addFacility: (b) => post('/lifecycle/facilities', b),
  updateFacility: (id, b) => patch(`/lifecycle/facilities/${id}`, b),
  deleteFacility: (id) => del(`/lifecycle/facilities/${id}`),
  employeeFacilities: (employeeId) => get(`/lifecycle/employees/${employeeId}/facilities`),
  addEmployeeFacility: (employeeId, b) => post(`/lifecycle/employees/${employeeId}/facilities`, b),
  employeeVehicles: (employeeId) => get(`/lifecycle/employees/${employeeId}/vehicles`),
  addVehicle: (employeeId, b) => post(`/lifecycle/employees/${employeeId}/vehicles`, b),
  updateVehicle: (employeeId, id, b) => patch(`/lifecycle/employees/${employeeId}/vehicles/${id}`, b),
  deleteVehicle: (employeeId, id) => del(`/lifecycle/employees/${employeeId}/vehicles/${id}`),
};

export const EXIT_KIND_LABEL = {
  resignation: 'Resignation',
  termination: 'Termination',
  retirement: 'Retirement',
  contract_end: 'Contract ended',
  death: 'Death',
  other: 'Other',
};
export const ASSIGNEE_LABEL = { hr: 'HR', manager: 'Manager', employee: 'Employee', user: 'Named person' };
// Exit reasons are the separation reasons of the events and reasons catalogue (people.eventReasons, AD-13).
