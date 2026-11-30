// Rehire from Exits (EV-11), as RigoHR's Re-Hire works: offered only on a completed separation that is not already
// rehired or rehire-requested; the form asks for the appointment and the new job placement.

/** Whether the exit row offers Rehire. */
export function canRehire(x) {
  return x?.status === 'completed' && !x.rehired_on && !x.rehire_pending;
}

/** The exit's rehire state as a dot and a word, or null when there is none. */
export function rehireStatus(x) {
  if (x?.rehired_on) return { tone: 'success', label: 'Rehired' };
  if (x?.rehire_pending) return { tone: 'warning', label: 'Rehire pending' };
  return null;
}

/** Split a unit into RigoHR's Department and Sub Department: a unit under a department is its sub department. */
export function splitUnit(units, unitId) {
  const u = units.find((x) => x.id === unitId);
  if (!u) return { departmentId: null, subId: null };
  const parent = u.parent_id ? units.find((x) => x.id === u.parent_id) : null;
  return parent ? { departmentId: parent.id, subId: u.id } : { departmentId: u.id, subId: null };
}

/** The fields RigoHR marks required on Re-Hire that are still empty (job status only when the company has any). */
export function rehireMissing(f, needsCategory) {
  const need = [
    ['rehireDate', 'rehire date'],
    ['jobLevel', 'level'],
    ['designationId', 'job title'],
    ...(needsCategory ? [['workerCategoryId', 'job status']] : []),
    ['branchId', 'branch'],
    ['departmentId', 'department'],
  ];
  return need.filter(([k]) => !String(f?.[k] ?? '').trim()).map(([, label]) => label);
}

/** The POST body from the form: the unit is the sub department when one is chosen, else the department. */
export function rehireBody(f) {
  const body = {
    rehireDate: f.rehireDate,
    jobLevel: f.jobLevel.trim(),
    designationId: f.designationId,
    branchId: f.branchId,
    orgUnitId: f.subId || f.departmentId,
  };
  for (const k of ['letterNumber', 'letterDate', 'workerCategoryId', 'workLocation', 'managerId', 'employmentType', 'grade', 'note']) {
    const v = typeof f[k] === 'string' ? f[k].trim() : f[k];
    if (v) body[k] = v;
  }
  return body;
}
