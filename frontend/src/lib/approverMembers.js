/**
 * Several approvers in one approval step (AD-5, Rigo's "Level N Approvers: one or more users or positions"). A step of
 * kind 'any' is decided by the first of its members who acts; 'all' waits for each of them. The step editor picks the
 * members in one multi-select, so each member is encoded as a single value: 'pos:manager', 'role:hr', 'user:<id>',
 * 'group:<id>'.
 */

export const POSITION_OPTIONS = [
  { value: 'pos:manager', label: 'Line manager' },
  { value: 'pos:manager2', label: "Manager's manager" },
  { value: 'pos:department_head', label: 'Department head' },
  { value: 'pos:branch_head', label: 'Branch head' },
];

export const MEMBER_ROLE_OPTIONS = [
  { value: 'role:hr', label: 'HR' },
  { value: 'role:payroll_admin', label: 'Payroll admin' },
  { value: 'role:attendance_admin', label: 'Attendance admin' },
  { value: 'role:recruiter', label: 'Recruiter' },
  { value: 'role:admin', label: 'Admin' },
];

export const SEVERAL_KINDS = ['any', 'all'];

export const DECIDE_OPTIONS = [
  { value: 'any', label: 'Any one of them' },
  { value: 'all', label: 'All of them' },
];

/** True for a step of several approvers. */
export function isSeveral(step) {
  return SEVERAL_KINDS.includes(step?.kind);
}

/** A member as one multi-select value. */
export function memberValue(m) {
  if (!m) return null;
  if (m.kind === 'role') return m.role ? `role:${m.role}` : null;
  if (m.kind === 'user') return m.userId ? `user:${m.userId}` : null;
  if (m.kind === 'group') return m.groupId ? `group:${m.groupId}` : null;
  return POSITION_OPTIONS.some((p) => p.value === `pos:${m.kind}`) ? `pos:${m.kind}` : null;
}

/** A multi-select value back as a member, or null for anything unknown. */
export function memberFromValue(v) {
  const i = typeof v === 'string' ? v.indexOf(':') : -1;
  if (i < 1) return null;
  const head = v.slice(0, i);
  const rest = v.slice(i + 1);
  if (!rest) return null;
  if (head === 'pos') return POSITION_OPTIONS.some((p) => p.value === v) ? { kind: rest } : null;
  if (head === 'role') return MEMBER_ROLE_OPTIONS.some((r) => r.value === v) ? { kind: 'role', role: rest } : null;
  if (head === 'user') return { kind: 'user', userId: rest };
  if (head === 'group') return { kind: 'group', groupId: rest };
  return null;
}

/** The members chosen in the multi-select, without repeats or unknown values. */
export function membersFromValues(values) {
  const seen = new Set();
  const out = [];
  for (const v of values ?? []) {
    const m = memberFromValue(v);
    if (m && !seen.has(v)) {
      seen.add(v);
      out.push(m);
    }
  }
  return out;
}

/** Grouped multi-select data: positions, roles, people (lk.users) and groups (lk.groups). */
export function memberOptions(lk) {
  const people = (lk?.users ?? []).map((u) => ({ value: `user:${u.value}`, label: u.label }));
  const groups = (lk?.groups ?? []).map((g) => ({ value: `group:${g.value}`, label: `Group: ${g.label}` }));
  return [
    { group: 'Positions', items: POSITION_OPTIONS },
    { group: 'Roles', items: MEMBER_ROLE_OPTIONS },
    ...(people.length ? [{ group: 'People', items: people }] : []),
    ...(groups.length ? [{ group: 'Groups', items: groups }] : []),
  ];
}

/** What one member is called, with names from the lookups. */
export function memberText(m, lk) {
  const v = memberValue(m);
  if (!v) return '?';
  if (m.kind === 'user') return lk?.users?.find((u) => u.value === m.userId)?.label ?? 'A named person';
  if (m.kind === 'group') return `Group: ${lk?.groups?.find((g) => g.value === m.groupId)?.label ?? '?'}`;
  return [...POSITION_OPTIONS, ...MEMBER_ROLE_OPTIONS].find((o) => o.value === v)?.label ?? '?';
}

/** "A or B" when any one decides, "A and B" when each must approve. */
export function severalText(step, lk) {
  const names = (step?.members ?? []).map((m) => memberText(m, lk));
  return names.join(step?.kind === 'all' ? ' and ' : ' or ');
}

/** Why the step cannot be saved yet, or null. */
export function severalProblem(step) {
  if (!isSeveral(step)) return null;
  const n = (step.members ?? []).filter((m) => memberValue(m)).length;
  if (n < 2) return 'Choose at least two approvers for this step.';
  if (n > 10) return 'At most 10 approvers in one step.';
  return null;
}
