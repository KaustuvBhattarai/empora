/**
 * Levels, units and locations as managed lists (docs/rigo-parity CH-3): what the Org structure page and the employee
 * form need, kept pure so it is unit-tested (managedLists.test.js).
 */

export const LISTS = {
  levels: {
    title: 'Levels',
    one: 'Level',
    hint: 'Levels in rank order, with their job type, as Rigo has them. Lists and reports sort people by this rank.',
    empty: 'Add your levels, or import them on Settings › Data import.',
  },
  'business-units': {
    title: 'Units',
    one: 'Unit',
    hint: 'The organisation units people belong to.',
    empty: 'Add your units, such as the companies of the group.',
  },
  locations: {
    title: 'Locations',
    one: 'Location',
    hint: 'Where people work, optionally within a branch.',
    empty: 'Add the places people work.',
  },
};

/** A code for a new item from its name: the name itself when it fits 20 characters. */
export function codeFor(name) {
  const t = String(name ?? '')
    .replace(/\s+/g, ' ')
    .trim();
  return t.length <= 20 ? t : t.slice(0, 20).trim();
}

/** What is sent to save an item: only the fields of that list, blanks as null. */
export function itemBody(list, d) {
  const out = { code: String(d.code ?? '').trim(), nameEn: String(d.nameEn ?? '').trim() };
  if (list === 'levels') out.rank = d.rank === '' || d.rank === null || d.rank === undefined ? null : Number(d.rank);
  // Rigo's Clerical / Non-clerical type of a level (AD-11), sent only when the form has it.
  if (list === 'levels' && d.jobType !== undefined) out.jobType = d.jobType || null;
  if (list === 'locations') out.branchId = d.branchId || null;
  if (d.id && d.active !== undefined) out.active = !!d.active;
  return out;
}

/** The line under a list naming the texts people have that are not in it. */
export function unlistedText(list, unlisted) {
  const n = unlisted.reduce((s, u) => s + u.count, 0);
  const what = LISTS[list].one.toLowerCase();
  return `${n} ${n === 1 ? 'person has a' : 'people have a'} ${what} not in this list. Add ${unlisted.length === 1 ? 'it' : 'them'} to link those people, or correct their records.`;
}

/** The select's value for a person's text: the item it names (in the item's own spelling), else the text itself. */
export function listValue(items, current) {
  if (!current) return null;
  const k = String(current).trim().toLowerCase();
  return (items ?? []).find((x) => x.name_en.trim().toLowerCase() === k)?.name_en ?? current;
}

/**
 * The options of a select for a person's level, unit or location: the active items (levels by rank), and the person's
 * own text when it is not one of them, so it stays shown and is kept on save.
 */
export function listOptions(items, current) {
  const sorted = [...(items ?? [])]
    .filter((x) => x.active !== false || x.name_en === current)
    .sort((a, b) => (a.rank ?? 1e9) - (b.rank ?? 1e9) || a.name_en.localeCompare(b.name_en));
  const out = sorted.map((x) => ({ value: x.name_en, label: x.name_en }));
  if (current && !out.some((o) => o.value.trim().toLowerCase() === String(current).trim().toLowerCase()))
    out.unshift({ value: current, label: `${current} (not in the list)` });
  return out;
}
