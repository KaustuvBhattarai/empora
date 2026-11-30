/** Overtime types, start and end times and HR assign (AT-17), the rest of the type form and the Automatic Overtime Rules
 * (PS-18), with Rigo's names (Overtime Types, Assign Overtime, Constraints, Eligibility, Calculation). */

const toMin = (hhmm) => Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3, 5));

/** Minutes from start to end ('HH:MM'); an end before the start is the next morning. 0 when either is missing or equal. */
export function timeSpan(start, end) {
  if (!/^\d{2}:\d{2}/.test(start ?? '') || !/^\d{2}:\d{2}/.test(end ?? '')) return 0;
  return (((toMin(end) - toMin(start)) % 1440) + 1440) % 1440;
}

/** '18:00 to 20:00' from the API's times ('18:00:00'), or '' without them. */
export function timeRange(start, end) {
  return start && end ? `${start.slice(0, 5)} to ${end.slice(0, 5)}` : '';
}

/** Rigo's tag for who started it: HR's assignment, approved without the chain, is "Admin". */
export const initiatedBy = (r) => (r?.assigned ? 'Admin' : 'Request');

/** A type's Calculation as Rigo shows it: '200% of the hourly wage' or 'Rs 150 per hour'. */
export function rateText(t) {
  if (t?.rateMethod === 'fixed') return `Rs ${Number(t.fixedRate).toLocaleString('en-IN')} per hour`;
  return `${Math.round(Number(t?.multiplier) * 100)}% of the hourly wage`;
}

/** A type in a select: 'Festival Overtime (200%)' or 'Casual worker (Rs 150 per hour)'. */
export const typeOption = (t) => ({
  value: t.id,
  label: `${t.name} (${t.rateMethod === 'fixed' ? `Rs ${Number(t.fixedRate).toLocaleString('en-IN')} per hour` : `${Math.round(Number(t.multiplier) * 100)}%`})`,
});

/** A type's Constraints in a line, or '' when it has none. */
export function constraintText(t) {
  const parts = [];
  if (t.minDayMin != null && t.maxDayMin != null) parts.push(`${t.minDayMin} to ${t.maxDayMin} min a day`);
  else if (t.minDayMin != null) parts.push(`at least ${t.minDayMin} min a day`);
  else if (t.maxDayMin != null) parts.push(`at most ${t.maxDayMin} min a day`);
  if (t.excludeBeforeMin) parts.push(`${t.excludeBeforeMin} min before office start not counted`);
  if (t.excludeAfterMin) parts.push(`${t.excludeAfterMin} min after office end not counted`);
  if (t.allowOnLeave === false) parts.push('not on leave days');
  return parts.join(' · ');
}

/** Who a type is for, in a line: 'Everyone', or the counts of levels, positions and categories it names. */
export function eligibilityText(t) {
  const n = (xs, one, many) => (xs?.length ? `${xs.length} ${xs.length === 1 ? one : many}` : '');
  const parts = [
    n(t.eligibleLevels, 'level', 'levels'),
    n(t.eligibleDesignationIds, 'position', 'positions'),
    n(t.eligibleCategoryIds, 'category', 'categories'),
  ].filter(Boolean);
  return parts.length ? parts.join(', ') : 'Everyone';
}

/** The form's values for a type (a new one when t has no id). The percentage is the multiplier × 100. */
export function typeForm(t) {
  if (!t?.id) {
    return {
      name: '',
      code: '',
      rateMethod: 'multiplier',
      percent: 150,
      fixedRate: '',
      componentCode: null,
      minDayMin: '',
      maxDayMin: '',
      excludeBeforeMin: 0,
      excludeAfterMin: 0,
      allowOnLeave: true,
      eligibleLevels: [],
      eligibleDesignationIds: [],
      eligibleCategoryIds: [],
    };
  }
  return {
    name: t.name,
    code: t.code,
    rateMethod: t.rateMethod ?? 'multiplier',
    percent: t.multiplier != null ? Math.round(t.multiplier * 100) : 150,
    fixedRate: t.fixedRate ?? '',
    componentCode: t.componentCode,
    minDayMin: t.minDayMin ?? '',
    maxDayMin: t.maxDayMin ?? '',
    excludeBeforeMin: t.excludeBeforeMin ?? 0,
    excludeAfterMin: t.excludeAfterMin ?? 0,
    allowOnLeave: t.allowOnLeave ?? true,
    eligibleLevels: t.eligibleLevels ?? [],
    eligibleDesignationIds: t.eligibleDesignationIds ?? [],
    eligibleCategoryIds: t.eligibleCategoryIds ?? [],
  };
}

const numOrNull = (x) => (x === '' || x == null ? null : Number(x));

/** The API body from the form: the percentage as a multiplier, empty minutes as none. */
export function typeBody(v) {
  const fixed = v.rateMethod === 'fixed';
  return {
    name: v.name.trim(),
    code: v.code.trim() || codeFromName(v.name),
    componentCode: v.componentCode,
    rateMethod: v.rateMethod,
    multiplier: fixed ? null : Number(v.percent) / 100,
    fixedRate: fixed ? Number(v.fixedRate) : null,
    minDayMin: numOrNull(v.minDayMin),
    maxDayMin: numOrNull(v.maxDayMin),
    excludeBeforeMin: Number(v.excludeBeforeMin) || 0,
    excludeAfterMin: Number(v.excludeAfterMin) || 0,
    allowOnLeave: !!v.allowOnLeave,
    eligibleLevels: v.eligibleLevels,
    eligibleDesignationIds: v.eligibleDesignationIds,
    eligibleCategoryIds: v.eligibleCategoryIds,
  };
}

/** Whether the form can be saved: a name, an earning, a rate (150% to 500%, or more than 0 per hour), min ≤ max. */
export function typeValid(v) {
  const rate = v.rateMethod === 'fixed' ? Number(v.fixedRate) > 0 : Number(v.percent) >= 150 && Number(v.percent) <= 500;
  const lo = numOrNull(v.minDayMin);
  const hi = numOrNull(v.maxDayMin);
  return !!(v.name.trim() && v.componentCode && rate && (lo == null || hi == null || lo <= hi));
}

/** Rigo's Automatic Overtime Rules: the kinds of day. */
export const AUTO_KINDS = [
  { value: 'regular', label: 'Regular days' },
  { value: 'holiday', label: 'Holidays' },
  { value: 'festival', label: 'Festival holidays' },
];

/** The rules form ({kind: {otTypeId, afterHours}}) from the API's list, and back: a kind with no type has no rule. */
export function autoRulesForm(rules) {
  const out = {};
  for (const k of AUTO_KINDS) {
    const r = (rules ?? []).find((x) => x.dayKind === k.value);
    out[k.value] = { otTypeId: r?.otTypeId ?? null, afterHours: r?.afterHours ?? (k.value === 'regular' ? 8 : 0) };
  }
  return out;
}

export function autoRulesBody(automaticOvertime, form) {
  return {
    automaticOvertime: !!automaticOvertime,
    rules: AUTO_KINDS.filter((k) => form[k.value]?.otTypeId).map((k) => ({
      dayKind: k.value,
      otTypeId: form[k.value].otTypeId,
      afterHours: Number(form[k.value].afterHours) || 0,
    })),
  };
}

/** The list filters the API takes, empty ones left out (type, employee, branch, department). */
export function otFilters(f) {
  const out = {};
  if (f.type) out.otTypeId = f.type;
  if (f.employee) out.employeeId = f.employee;
  if (f.branch) out.branchId = f.branch;
  if (f.unit) out.orgUnitId = f.unit;
  return out;
}

/** A per-person result list ({employeeId, id} or {employeeId, error}) as counts and the reasons of the refused. */
export function resultSummary(results, nameOf) {
  const refused = results.filter((x) => x.error);
  return { done: results.length - refused.length, refused: refused.map((x) => `${nameOf(x.employeeId)}: ${x.error}`) };
}

/** A new type's code from its name, as the server makes it: 'Festival Overtime' -> 'FESTIVAL_OVERTIME'. */
export function codeFromName(name) {
  const code = (name ?? '')
    .toUpperCase()
    .replace(/[^A-Z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 30);
  if (!code) return '';
  return /^[A-Z]/.test(code) ? code : `OT_${code}`.slice(0, 30);
}
