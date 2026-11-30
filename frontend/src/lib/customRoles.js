/**
 * A company's own roles (docs/rigo-parity/10-admin.md AD-10): rights from Empora's catalogue, each standing for a
 * built-in role, so a custom role never gives more than the built-in roles it lists. The server checks everything;
 * this only shapes the Roles tab. Pure, so it is unit-tested (customRoles.test.js).
 */
import { ROLE_LABEL } from './access';

/** The two steps of the new-role sheet, as Rigo's Module rights and Administrative rights. */
export const ROLE_STEPS = [
  { value: 'module', label: 'Module rights' },
  { value: 'admin', label: 'Administrative rights' },
];

/** The catalogue's rights of one group, in catalogue order. */
export function rightsOf(catalogue, group) {
  return (catalogue?.rights ?? []).filter((r) => r.group === group);
}

/** The built-in roles a set of rights gives, in the catalogue's order, as labels ("HR, Payroll admin"). */
export function grantsLabel(catalogue, rights) {
  const keys = new Set(rights ?? []);
  const roles = [...new Set((catalogue?.rights ?? []).filter((r) => keys.has(r.key)).flatMap((r) => r.grants))];
  return roles.map((r) => ROLE_LABEL[r] ?? r).join(', ');
}

/** The labels of a role's rights ("Payroll, Leave and time"); keys no longer in the catalogue are left out. */
export function rightsLabel(catalogue, rights) {
  const keys = new Set(rights ?? []);
  return (catalogue?.rights ?? [])
    .filter((r) => keys.has(r.key))
    .map((r) => r.label)
    .join(', ');
}

/** Toggle one right in a list, keeping the catalogue's order. */
export function toggleRight(catalogue, rights, key, on) {
  const keys = new Set(rights ?? []);
  if (on) keys.add(key);
  else keys.delete(key);
  return (catalogue?.rights ?? []).map((r) => r.key).filter((k) => keys.has(k));
}

/** What is sent to create a role or change its name and description. */
export function roleBody(d) {
  return {
    name: String(d.name ?? '').trim(),
    description: String(d.description ?? '').trim() || null,
    ...(d.id ? {} : { rights: d.rights ?? [] }),
  };
}

/** Whether a draft can be saved: a name and at least one right. */
export function roleReady(d) {
  return String(d?.name ?? '').trim().length > 0 && (d?.rights ?? []).length > 0;
}

/** People who can be added to a role: active accounts not holding it yet, by name. */
export function holderOptions(users, role) {
  const have = new Set((role?.holders ?? []).map((h) => h.id));
  return (users ?? [])
    .filter((u) => u.status === 'active' && !have.has(u.id))
    .sort((a, b) => a.name.localeCompare(b.name))
    .map((u) => ({ value: u.id, label: `${u.name} (${u.email})` }));
}

/** The custom roles to add and to take away when a person's picks change from `before` to `after`. */
export function roleChanges(before, after) {
  const was = new Set(before ?? []);
  const now = new Set(after ?? []);
  return { add: [...now].filter((x) => !was.has(x)), remove: [...was].filter((x) => !now.has(x)) };
}
