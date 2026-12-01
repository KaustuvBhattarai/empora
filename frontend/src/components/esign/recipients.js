import { assignComposed } from './compose';
import { cleanBox, FIELD_TYPES, kindOf } from './fields';

/**
 * The people on a document and what each does: 'sign' (signs and fills in their fields, in the signing order) or
 * 'view' (gets a copy: no fields, never signs, told when it is sent and given the signed copy at the end).
 * A person: {employeeId, name, role, placements}.
 */
export const ROLES = [
  { value: 'sign', label: 'Signs' },
  { value: 'view', label: 'Gets a copy' },
];

export const roleOf = (p) => (p?.role === 'view' ? 'view' : 'sign');
export const signs = (p) => roleOf(p) === 'sign';

/** The people of a saved draft (older drafts have no role: they all sign). */
export const peopleFromDraft = (draft) =>
  (draft?.signers ?? []).map((s) => ({
    employeeId: s.employeeId,
    name: s.name,
    role: roleOf(s),
    placements: roleOf(s) === 'view' ? [] : s.placements ?? [],
  }));

/** New people added from the employee search (as signers), skipping anyone already on the list. */
export function addPeople(people, ids, employees) {
  const have = new Set(people.map((p) => p.employeeId));
  const fresh = [...new Set(ids)]
    .filter((id) => id && !have.has(id))
    .map((id) => ({ employeeId: id, name: employees?.find((e) => e.id === id)?.name_en ?? 'Employee', role: 'sign', placements: [] }));
  return fresh.length ? [...people, ...fresh] : people;
}

/** Person `i` given `role`; a copy loses every field (callers ask first when there are any). */
export function setRole(people, i, role) {
  return people.map((p, j) => {
    if (j !== i) return p;
    if (role === 'view') {
      const { addedFor: _drop, ...rest } = p;
      return { ...rest, role: 'view', placements: [] };
    }
    return { ...p, role: 'sign' };
  });
}

/** Person `i` swapped with the signer before (d = -1) or after (d = 1); copies are not in the order and stay put. */
export function moveSigner(people, i, d) {
  let j = i + d;
  while (j >= 0 && j < people.length && !signs(people[j])) j += d;
  if (j < 0 || j >= people.length || !signs(people[i])) return people;
  const out = [...people];
  [out[i], out[j]] = [out[j], out[i]];
  return out;
}

/** Each signer's place in the signing order (1, 2, …) by employee id; copies have none. */
export function signingOrder(people) {
  const out = {};
  let n = 0;
  for (const p of people) if (signs(p)) out[p.employeeId] = ++n;
  return out;
}

/**
 * The written document's places given to the people chosen for them (`who`: {company, recipient}): whoever is chosen
 * signs (a copy chosen for a place becomes a signer), and someone new is added as a signer.
 */
export function assignPlaces(people, placed, who) {
  return assignComposed(people, placed, who).map((p) => ({ ...p, role: p.placements.some((b) => b.composed) ? 'sign' : roleOf(p) }));
}

/** `who` without anyone who is no longer on the list or now only gets a copy (their places are open again). */
export function dropWho(who, people) {
  const ok = new Set(people.filter(signs).map((p) => p.employeeId));
  const out = { ...who };
  for (const r of ['company', 'recipient']) if (out[r] && !ok.has(out[r].employeeId)) out[r] = null;
  return out;
}

/** The written document's place groups nobody is chosen for yet ('company', 'recipient'). */
export const unassignedPlaces = (placed, who) => ['company', 'recipient'].filter((r) => placed?.[r]?.length && !who?.[r]);

/**
 * What stops the people and fields step, first problem first (null when it can be left). `unassigned`: the place
 * groups with nobody chosen; `prefilled`: HR's own fields.
 */
export function peopleProblem(people, { unassigned = [], prefilled = [] } = {}) {
  const signers = people.filter(signs);
  if (!signers.length) return 'Add at least one person who signs.';
  if (unassigned.length)
    return unassigned.length === 2
      ? "Choose who signs for the company and who the document is for."
      : unassigned[0] === 'company'
        ? 'Choose who signs for the company.'
        : 'Choose who the document is for.';
  const copiesWithFields = people.filter((p) => !signs(p) && p.placements?.length);
  if (copiesWithFields.length) return `${copiesWithFields.map((p) => p.name).join(', ')} only gets a copy, so remove their fields.`;
  const needsSig = signers.filter((p) => !p.placements.some((b) => kindOf(b) === 'signature'));
  if (needsSig.length) return `Place a signature box for ${needsSig.map((p) => p.name).join(', ')}.`;
  if (prefilled.some((b) => kindOf(b) !== 'checkbox' && !(b.value ?? '').trim())) return 'Fill in your own fields or remove them.';
  const all = signers.flatMap((p) => p.placements);
  if (all.some((b) => FIELD_TYPES[kindOf(b)].labelled && kindOf(b) !== 'checkbox' && !(b.label ?? '').trim()))
    return 'Give every text, number and dropdown field a label, so people know what to fill in.';
  if (all.some((b) => FIELD_TYPES[kindOf(b)].choices && (b.options ?? []).filter((o) => o.trim()).length < 2))
    return 'Every dropdown needs at least two options.';
  return null;
}

/** The request body's people: each with their role; a copy never carries fields. */
export const signersBody = (people) =>
  people.map((p) =>
    signs(p)
      ? { employeeId: p.employeeId, role: 'sign', placements: (p.placements ?? []).map(cleanBox) }
      : { employeeId: p.employeeId, role: 'view' },
  );

/** "2 signatures, date" for a list of fields. */
export function fieldSummary(placements) {
  if (!placements?.length) return 'No fields';
  const counts = {};
  for (const b of placements) {
    const k = FIELD_TYPES[kindOf(b)].label.toLowerCase();
    counts[k] = (counts[k] ?? 0) + 1;
  }
  const s = Object.entries(counts)
    .map(([k, n]) => (n > 1 ? `${n} ${k}s` : k))
    .join(', ');
  return s.charAt(0).toUpperCase() + s.slice(1);
}
