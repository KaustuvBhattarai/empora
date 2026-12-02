/**
 * The reporting tree behind the org chart: who reports to whom, sizes, depths, and the helpers the chart needs to
 * decide what is open (levels, focus, the path to a person) and to find people.
 *
 * Parents come from `parent_id` (the nearest visible manager) and fall back to `manager_id`. Anyone whose manager is
 * missing, is themselves, or would close a loop becomes a root, with the same loop rule as the server's build_tree:
 * walking up from each person in turn, a person whose chain comes back to a person already met loses their link.
 */

const nameOf = (node) => node?.name_en ?? '';

/** Sort ids: biggest team first, then by name (accents and case ignored), then by id so the order is total. */
function byTeamThenName(byId, size) {
  return (a, b) =>
    (size.get(b) ?? 0) - (size.get(a) ?? 0) ||
    nameOf(byId.get(a)).localeCompare(nameOf(byId.get(b)), 'en', { sensitivity: 'base' }) ||
    (a < b ? -1 : a > b ? 1 : 0);
}

/**
 * @param {Array<object>} nodes API rows ({ id, name_en, parent_id, manager_id, ... }).
 * @returns {{ byId: Map, roots: string[], children: Map<string, string[]>, parent: Map<string, string|null>,
 *   size: Map<string, number>, depth: Map<string, number>, orphans: string[] }}
 *   `children` has an entry only for people with at least one report.
 */
export function buildTree(nodes) {
  const list = (nodes ?? []).filter((n) => n && n.id != null);
  const byId = new Map(list.map((n) => [n.id, n]));
  const up = new Map();
  for (const n of list) {
    const p = n.parent_id ?? n.manager_id;
    if (p != null && p !== n.id && byId.has(p)) up.set(n.id, p);
  }
  // Break loops: walk up from each person; a chain that meets someone twice cuts this person's own link. A chain known
  // to end at a root stays that way (links are only ever removed), so walks stop there and the pass stays linear.
  const clean = new Set();
  for (const n of list) {
    const seen = new Set([n.id]);
    let cur = up.get(n.id);
    let looped = false;
    while (cur != null && !clean.has(cur)) {
      if (seen.has(cur)) {
        looped = true;
        break;
      }
      seen.add(cur);
      cur = up.get(cur);
    }
    if (looped) {
      up.delete(n.id);
      clean.add(n.id);
    } else for (const id of seen) clean.add(id);
  }

  const children = new Map();
  const parent = new Map();
  const roots = [];
  for (const n of list) {
    const p = up.get(n.id) ?? null;
    parent.set(n.id, p);
    if (p == null) roots.push(n.id);
    else if (children.has(p)) children.get(p).push(n.id);
    else children.set(p, [n.id]);
  }

  // Depth top-down and size bottom-up, without recursion (a long chain must not overflow the stack).
  const depth = new Map();
  const order = [];
  const stack = roots.map((id) => [id, 0]);
  while (stack.length) {
    const [id, d] = stack.pop();
    depth.set(id, d);
    order.push(id);
    for (const c of children.get(id) ?? []) stack.push([c, d + 1]);
  }
  const size = new Map();
  for (let i = order.length - 1; i >= 0; i--) {
    const id = order[i];
    let s = 0;
    for (const c of children.get(id) ?? []) s += 1 + size.get(c);
    size.set(id, s);
  }

  const cmp = byTeamThenName(byId, size);
  roots.sort(cmp);
  for (const kids of children.values()) kids.sort(cmp);
  const orphans = roots.filter((id) => !children.has(id));
  return { byId, roots, children, parent, size, depth, orphans };
}

/** The people above `id`, the top root first; `id` itself is not included. */
export function ancestors(tree, id) {
  const out = [];
  const seen = new Set([id]);
  let p = tree.parent.get(id);
  while (p != null && !seen.has(p)) {
    out.push(p);
    seen.add(p);
    p = tree.parent.get(p);
  }
  return out.reverse();
}

/** The people whose reports are shown when the chart is opened `level` levels deep (1 = the roots' reports). */
export function expandToLevel(tree, level) {
  const out = new Set();
  if (!(level > 0)) return out;
  for (const id of tree.children.keys()) if ((tree.depth.get(id) ?? 0) < level) out.add(id);
  return out;
}

/** Only the chain from the root down to `id`, and `id`'s own reports, are open. */
export function focusSet(tree, id) {
  if (!tree.byId.has(id)) return new Set();
  const out = new Set(ancestors(tree, id));
  if (tree.children.has(id)) out.add(id);
  return out;
}

/** `expanded` plus everyone above `id`, so `id` is drawn. Returns a new set. */
export function withPathTo(tree, expanded, id) {
  const out = new Set(expanded ?? []);
  for (const a of ancestors(tree, id)) out.add(a);
  return out;
}

/** How many people below `id` are not drawn because `id`, or someone between, is collapsed. */
export function hiddenCount(tree, expanded, id) {
  if (!tree.children.has(id)) return 0;
  if (!expanded?.has(id)) return tree.size.get(id) ?? 0;
  let hidden = 0;
  const stack = [...tree.children.get(id)];
  while (stack.length) {
    const c = stack.pop();
    if (!tree.children.has(c)) continue;
    if (expanded.has(c)) stack.push(...tree.children.get(c));
    else hidden += tree.size.get(c) ?? 0;
  }
  return hidden;
}

/** Everyone drawn, in pre-order (a manager before their reports, reports in chart order). */
export function visibleIds(tree, expanded) {
  const out = [];
  const stack = [...tree.roots].reverse();
  while (stack.length) {
    const id = stack.pop();
    out.push(id);
    if (expanded?.has(id)) {
      const kids = tree.children.get(id);
      if (kids) for (let i = kids.length - 1; i >= 0; i--) stack.push(kids[i]);
    }
  }
  return out;
}

/** Lower case with accents removed, so "Ćaro" matches "caro". */
export function fold(text) {
  return String(text ?? '')
    .normalize('NFD')
    .replace(/\p{M}+/gu, '')
    .toLowerCase()
    .trim();
}

const searchIndex = new WeakMap();

function indexOf(tree) {
  let idx = searchIndex.get(tree);
  if (idx) return idx;
  idx = [];
  for (const [id, n] of tree.byId) {
    const name = fold(n.name_en);
    idx.push({
      id,
      name,
      words: name.split(/[\s.,'’-]+/).filter(Boolean),
      other: [n.functional_title, n.designation, n.unit_name].map(fold).filter(Boolean),
    });
  }
  searchIndex.set(tree, idx);
  return idx;
}

/**
 * People matching `query`, best first: the name starts with it, then a word of the name starts with it (every word of
 * a several-word query must start a word of the name), then the name, title, designation or unit contains it. Ties go
 * by name, then id. Case and accents are ignored.
 */
export function searchNodes(tree, query, limit = 8) {
  const q = fold(query);
  if (!q) return [];
  const terms = q.split(/\s+/).filter(Boolean);
  const hits = [];
  for (const e of indexOf(tree)) {
    let rank = -1;
    if (e.name.startsWith(q)) rank = 0;
    else if (terms.every((t) => e.words.some((w) => w.startsWith(t)))) rank = 1;
    else if (e.name.includes(q) || e.other.some((s) => s.includes(q))) rank = 2;
    if (rank >= 0) hits.push([rank, e]);
  }
  hits.sort(([ra, a], [rb, b]) => ra - rb || a.name.localeCompare(b.name, 'en') || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  return hits.slice(0, Math.max(0, limit)).map(([, e]) => e.id);
}
