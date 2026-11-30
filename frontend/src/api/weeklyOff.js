import { del, download, get, patch, post, qs } from './client';

/** Holiday groups (LV-7): branches and people that share holidays. */
export const holidayGroups = {
  list: () => get('/shifts/holiday-groups'),
  create: (b) => post('/shifts/holiday-groups', b),
  update: (id, b) => patch(`/shifts/holiday-groups/${id}`, b),
  remove: (id) => del(`/shifts/holiday-groups/${id}`),
};

/** The weekly off rule of the company and of single employees, by date (LV-15). */
export const weeklyOff = {
  company: () => get('/attendance/weekly-off/company'),
  setCompany: (b) => post('/attendance/weekly-off/company', b),
  removeCompanyRule: (id) => del(`/attendance/weekly-off/company/${id}`),
  employees: (q) => get('/attendance/weekly-off/employees', q),
  employeesCsv: (q) => download(`/attendance/weekly-off/employees${qs({ ...q, format: 'csv' })}`, 'employee-weekly-off.csv'),
  setEmployee: (b) => post('/attendance/weekly-off/employees', b),
  removeEmployeeRule: (id) => del(`/attendance/weekly-off/employees/${id}`),
  importEmployees: (rows) => post('/attendance/weekly-off/employees/import', { rows }),
};
