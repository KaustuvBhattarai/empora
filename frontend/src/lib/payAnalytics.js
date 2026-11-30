// Pay Analytics in Insights (PR-20): the tables behind each chart, in the same unit and rounding as the server's CSV
// (server/empora/insights/pay_analytics.py), so a chart, its table and its download hold the same numbers.

export const UNITS = {
  thousands: { label: 'Thousands', short: 'Rs thousand', div: 1_000 },
  lakhs: { label: 'Lakhs', short: 'Rs lakh', div: 100_000 },
};
export const METRICS = [
  { value: 'gross', label: 'Gross' },
  { value: 'net', label: 'Net' },
  { value: 'taxes', label: 'Taxes' },
];
// Rigo's Pay Component Analytics: every component but basic, in its order.
export const CHART_COMPONENTS = ['gross', 'net', 'other', 'rf', 'taxes'];
const SHORT = 3;

/** Rupees in thousands or lakhs, two decimals, halves up (the server's `in_unit`). */
export function inUnit(v, unit) {
  if (v === null || v === undefined) return null;
  return Math.floor((v / UNITS[unit].div) * 100 + 0.5) / 100;
}

/** The change from the month before, with an arrow that follows its sign. */
export function changeText(change, pct, unit) {
  if (change === null || change === undefined) return null;
  const arrow = change > 0 ? '↑' : change < 0 ? '↓' : '→';
  const n = inUnit(change, unit).toLocaleString('en-US');
  return pct === null || pct === undefined ? `${arrow} ${n}` : `${arrow} ${n} (${pct.toLocaleString('en-US')}%)`;
}

/** The scope choices of the Pay components chart: the organisation, each branch, each department. */
export function scopeOptions(pa) {
  const of = (kind, groups) => groups.map((g) => ({ value: `${kind}:${g.id ?? 'none'}`, label: g.label }));
  return [
    { value: 'organization', label: 'Organisation' },
    ...(pa.branches.length ? [{ group: 'Branches', items: of('branch', pa.branches) }] : []),
    ...(pa.departments.length ? [{ group: 'Departments', items: of('department', pa.departments) }] : []),
  ];
}

export function scoped(pa, scope) {
  if (!scope || scope === 'organization') return pa.organization;
  const [kind, id] = scope.split(':');
  const groups = kind === 'branch' ? pa.branches : pa.departments;
  return groups.find((g) => (g.id ?? 'none') === id) ?? pa.organization;
}

const labelOf = (pa, key) => pa.components.find((c) => c.key === key)?.label ?? key;
const last = (values, n) => values.slice(-n);

/** Pay components over the last three months for one scope: one row per component. */
export function componentTable(pa, scope, unit) {
  const g = scoped(pa, scope);
  return {
    months: last(pa.months, SHORT),
    rows: CHART_COMPONENTS.map((k) => ({
      key: k,
      label: labelOf(pa, k),
      values: last(g.components[k].values, SHORT).map((v) => inUnit(v, unit)),
    })),
  };
}

/** One metric per branch or department over the last three months. */
export function groupTable(pa, groups, metric, unit) {
  return {
    months: last(pa.months, SHORT),
    rows: groups.map((g) => ({
      key: g.id ?? 'none',
      label: g.label,
      values: last(g.components[metric].values, SHORT).map((v) => inUnit(v, unit)),
    })),
  };
}

/** Six months with the change from the month before: the organisation's components, or one metric per department. */
export function varianceTable(pa, unit, metric = null) {
  const rows = metric
    ? pa.departments.map((g) => ({ key: g.id ?? 'none', label: g.label, s: g.components[metric] }))
    : pa.components.map((c) => ({ key: c.key, label: c.label, s: pa.organization.components[c.key] }));
  return {
    months: pa.months,
    rows: rows.map(({ key, label, s }) => ({
      key,
      label,
      values: s.values.map((v) => inUnit(v, unit)),
      change: inUnit(s.change, unit),
      pct: s.pct,
      text: changeText(s.change, s.pct, unit),
    })),
  };
}
