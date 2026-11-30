/**
 * My team (CH-16): the views of GET /people/my-team and the tree of the people listed, by who reports to whom.
 */

export const TEAM_VIEWS = [
  { value: 'direct', label: 'Direct reports' },
  { value: 'branch', label: 'My branch' },
  { value: 'department', label: 'My department' },
];

/** The views to offer: Direct reports always; My branch and My department only for a head (a non-zero count). */
export function teamViews(counts = {}) {
  return TEAM_VIEWS.filter((v) => v.value === 'direct' || (counts[v.value] ?? 0) > 0).map((v) => ({
    value: v.value,
    label: `${v.label} ${counts[v.value] ?? 0}`,
  }));
}

/**
 * The people as a tree: each person under their manager when the manager is listed too, otherwise at the top.
 * Returns [{ person, depth }] in display order (managers first, then their reports by name). A loop in the data
 * (never expected) cannot hang it: each person is placed once.
 */
export function teamTree(people = []) {
  const ids = new Set(people.map((p) => p.id));
  const under = new Map();
  const roots = [];
  for (const p of people) {
    if (p.manager_id && ids.has(p.manager_id) && p.manager_id !== p.id) {
      if (!under.has(p.manager_id)) under.set(p.manager_id, []);
      under.get(p.manager_id).push(p);
    } else roots.push(p);
  }
  const byName = (a, b) => (a.name_en ?? '').localeCompare(b.name_en ?? '');
  const out = [];
  const seen = new Set();
  const walk = (p, depth) => {
    if (seen.has(p.id)) return;
    seen.add(p.id);
    out.push({ person: p, depth });
    for (const c of [...(under.get(p.id) ?? [])].sort(byName)) walk(c, depth + 1);
  };
  for (const r of [...roots].sort(byName)) walk(r, 0);
  // People caught in a reporting loop have no root; list them at the top.
  for (const p of [...people].sort(byName)) walk(p, 0);
  return out;
}
