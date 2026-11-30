/**
 * Filters of the report builder and of the catalogue's report window (RigoHR's filter bar, RP-3).
 */

export const OP_LABEL = {
  eq: 'is',
  neq: 'is not',
  in: 'is any of',
  not_in: 'is none of',
  contains: 'contains',
  starts: 'starts with',
  gt: 'is more than',
  gte: 'is at least',
  lt: 'is less than',
  lte: 'is at most',
  empty: 'is empty',
  not_empty: 'is not empty',
};

const OPS_FOR = {
  text: ['eq', 'neq', 'contains', 'starts', 'empty', 'not_empty'],
  // A column with a pick list: chosen values, any of several (RigoHR's Include) or none of them (its Leave out).
  pick: ['eq', 'neq', 'in', 'not_in', 'contains', 'starts', 'empty', 'not_empty'],
  number: ['eq', 'neq', 'gt', 'gte', 'lt', 'lte', 'empty', 'not_empty'],
  date: ['eq', 'gt', 'gte', 'lt', 'lte', 'empty', 'not_empty'],
  bool: ['eq', 'neq'],
};

/** The conditions a column offers: its type's, and "is any of" / "is none of" when it has a pick list. */
export function opsFor(column) {
  const t = column?.type ?? 'text';
  if (t === 'text') return column?.options ? OPS_FOR.pick : OPS_FOR.text;
  return OPS_FOR[t] ?? OPS_FOR.text;
}

export const isListOp = (op) => op === 'in' || op === 'not_in';

/** The value control a filter shows: a pick list (one or several values), or the type's own control. */
export function valueControl(column, op) {
  if (op === 'empty' || op === 'not_empty') return 'none';
  if (column?.options && (isListOp(op) || op === 'eq' || op === 'neq')) return isListOp(op) ? 'multi' : 'single';
  return column?.type ?? 'text';
}

/** Keep what was entered when the condition changes between one value and several. */
export function valueForOp(op, value) {
  if (isListOp(op)) {
    if (Array.isArray(value)) return value;
    return value === '' || value === null || value === undefined ? [] : [String(value)];
  }
  return Array.isArray(value) ? (value[0] ?? '') : value;
}

/** RigoHR's "Find a person" box over the rows a report has loaded: employee code or name. */
export function findPerson(rows, needle) {
  const n = (needle ?? '').trim().toLowerCase();
  if (!n) return rows;
  return rows.filter((r) => [r.emp_code, r.name, r.name_en, r.employee].some((v) => typeof v === 'string' && v.toLowerCase().includes(n)));
}
