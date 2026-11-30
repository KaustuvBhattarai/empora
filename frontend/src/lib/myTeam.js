/**
 * My team (CH-16): the views of GET /people/my-team and the tree of the people listed, by who reports to whom. A
 * named proxy (CH-15) also has "People I file for".
 */

export const TEAM_VIEWS = [
  { value: 'direct', label: 'Direct reports' },
  { value: 'branch', label: 'My branch' },
  { value: 'department', label: 'My department' },
  { value: 'proxied', label: 'People I file for' },
];

/**
 * The views to offer: Direct reports (left out only for someone who reports nobody and files for people as a proxy);
 * My branch, My department and People I file for only when there is someone in them.
 */
export function teamViews(counts = {}) {
  const n = (v) => counts[v] ?? 0;
  const direct = n('direct') > 0 || n('proxied') === 0;
  return TEAM_VIEWS.filter((v) => (v.value === 'direct' ? direct : n(v.value) > 0)).map((v) => ({
    value: v.value,
    label: `${v.label} ${n(v.value)}`,
  }));
}

/** What a proxy may file for each kind of "Request for…" (scopes of GET /people/my-team?view=proxied). */
export const KIND_SCOPE = { leave: 'leave', time: 'attendance', ot: 'overtime' };

/** The request kinds to offer for a person: all of them, or for a proxy's row only those within its scopes. */
export function requestKinds(kinds, scopes) {
  if (!Array.isArray(scopes)) return kinds;
  return kinds.filter((k) => scopes.includes(KIND_SCOPE[k.value]));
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
