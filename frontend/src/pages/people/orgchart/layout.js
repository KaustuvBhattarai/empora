/**
 * Tidy top-down layout of the org chart (Reingold–Tilford style, on contours).
 *
 * Every subtree is described by its contour: for each level band below its top, the leftmost and rightmost x it
 * occupies, relative to the subtree's anchor. A band is the vertical slice from one level's top to the next level's top,
 * so it holds the level's cards and the connectors under them; the extent of a parent's bus (the horizontal connector
 * line) is part of its band, which keeps connectors clear of other cards too. Siblings are packed against each other's
 * contours, once from the left and once from the right, and the two packings are averaged: both keep every pair of
 * siblings apart, so their average does as well, and small subtrees between big ones are spread evenly instead of
 * bunching up on one side. Merging contours costs the height of each subtree, so the whole layout is O(n · depth).
 *
 * Leaf reports (people with nobody below them, and open-role ghosts) are stacked in a column under their manager once
 * there are `stackMin` of them, with a spine on the left (two columns either side of the spine above `stackTwoCols`);
 * reports who have their own reports spread to the right of the column. A column is one unit for packing, anchored at
 * its cards' centre (one column) or at the spine (two columns), and the manager is centred over the anchors of the first
 * and last unit, like any parent.
 *
 * Several roots sit side by side, `forestGap` apart. When there is more than one root, the roots with nobody below them
 * go in a grid on the right, the "No manager set" group, and open roles with no anchor in the chart go in an "Open roles"
 * group after it. Positions are whole pixels so cards stay crisp, and the result does not depend on anything but the
 * input.
 */

export const LAYOUT_DEFAULTS = Object.freeze({
  openRoles: [],
  nodeW: 248,
  nodeH: 92,
  rootW: 288,
  rootH: 112,
  hGap: 24,
  vGap: 72,
  stackMin: 4,
  stackTwoCols: 10,
  forestGap: 96,
  // Beyond the shared contract: spacing inside a stacked column and the groups' frame.
  stackGap: 16,
  spineInset: 20,
  groupPad: 24,
  groupHeader: 44,
});

export const GROUP_LABELS = Object.freeze({ unassigned: 'No manager set', 'open-roles': 'Open roles' });

/** The layout key of an open role's ghost card. */
export const roleKey = (id) => `role:${id}`;

const EMPTY = Object.freeze([]);

function resolveOpts(opts) {
  const o = { ...LAYOUT_DEFAULTS };
  for (const [k, v] of Object.entries(opts ?? {})) if (v !== undefined && v !== null) o[k] = v;
  if (!Array.isArray(o.openRoles)) o.openRoles = [];
  return o;
}

/** What each drawn person shows under them: the stacked column (if any) and the other reports, in visual order. */
function makePlanner(tree, expanded, o) {
  const rolesByAnchor = new Map();
  const loose = [];
  for (const r of o.openRoles) {
    if (!r || r.id == null) continue;
    const a = r.anchor_id;
    if (a != null && tree.byId.has(a)) {
      if (rolesByAnchor.has(a)) rolesByAnchor.get(a).push(r);
      else rolesByAnchor.set(a, [r]);
    } else loose.push(r);
  }
  const isOpen = (id) => !!expanded?.has(id);
  // A person's open roles show with their reports; someone with no reports has nothing to collapse, so theirs always show.
  const shownRoles = (id) => {
    const rs = rolesByAnchor.get(id);
    if (!rs) return EMPTY;
    return !tree.children.has(id) || isOpen(id) ? rs : EMPTY;
  };
  const isLeaf = (id) => !tree.children.has(id) && shownRoles(id).length === 0;
  const plan = (id) => {
    const persons = isOpen(id) ? (tree.children.get(id) ?? EMPTY) : EMPTY;
    const roles = shownRoles(id).map((r) => roleKey(r.id));
    if (!persons.length && !roles.length) return null;
    let leaves = roles.length;
    for (const p of persons) if (isLeaf(p)) leaves++;
    if (leaves >= o.stackMin) {
      const column = persons.filter(isLeaf).concat(roles);
      return { column, others: persons.filter((p) => !isLeaf(p)), twoCols: column.length > o.stackTwoCols };
    }
    return { column: EMPTY, others: [...persons, ...roles], twoCols: false };
  };
  return { plan, loose, rolesByAnchor };
}

/**
 * The keys drawn directly under `id` when `expanded` is open, in visual order (the stacked column first, top to bottom
 * and then the second column, then the other reports left to right). Empty when nothing is drawn under `id`.
 */
export function childrenInOrder(tree, expanded, id, opts) {
  const p = makePlanner(tree, expanded, resolveOpts(opts)).plan(id);
  return p ? [...p.column, ...p.others] : [];
}

/**
 * Pack contours side by side, `gap` apart, and return each one's anchor offset (the first at 0). Left-packed and
 * right-packed offsets are averaged.
 */
function pack(conts, gap) {
  const n = conts.length;
  if (n === 1) return [0];
  const left = new Array(n);
  left[0] = 0;
  let edge = conts[0].r.slice();
  for (let i = 1; i < n; i++) {
    const c = conts[i];
    let s = -Infinity;
    const m = Math.min(edge.length, c.l.length);
    for (let b = 0; b < m; b++) s = Math.max(s, edge[b] - c.l[b] + gap);
    left[i] = s;
    for (let b = 0; b < c.r.length; b++) edge[b] = b < edge.length ? Math.max(edge[b], c.r[b] + s) : c.r[b] + s;
  }
  const right = new Array(n);
  right[n - 1] = 0;
  edge = conts[n - 1].l.slice();
  for (let i = n - 2; i >= 0; i--) {
    const c = conts[i];
    let s = Infinity;
    const m = Math.min(edge.length, c.r.length);
    for (let b = 0; b < m; b++) s = Math.min(s, edge[b] - c.r[b] - gap);
    right[i] = s;
    for (let b = 0; b < c.l.length; b++) edge[b] = b < edge.length ? Math.min(edge[b], c.l[b] + s) : c.l[b] + s;
  }
  const shift = right[0];
  return left.map((x, i) => (x + right[i] - shift) / 2);
}

/**
 * @param {{ byId: Map, roots: string[], children: Map }} tree from buildTree.
 * @param {Set<string>} expanded people whose reports are drawn.
 * @param {object} [opts] see LAYOUT_DEFAULTS.
 * @returns {{ boxes: Map<string, object>, edges: Array<object>, groups: Array<object>, bounds: object, opts: object }}
 */
export function layoutForest(tree, expanded, opts) {
  const o = resolveOpts(opts);
  const { nodeW: W, nodeH: H, rootW, rootH, hGap, vGap, stackGap, spineInset, groupPad, groupHeader, forestGap } = o;
  const { plan, loose, rolesByAnchor } = makePlanner(tree, expanded, o);
  const roleKeys = new Set();
  for (const rs of rolesByAnchor.values()) for (const r of rs) roleKeys.add(roleKey(r.id));

  const band1 = rootH + vGap;
  const bandH = H + vGap;
  const bandTop = (b) => (b === 0 ? 0 : band1 + (b - 1) * bandH);
  const bandAt = (y) => (y < band1 ? 0 : 1 + Math.floor((y - band1) / bandH));

  // key -> { kids: [{ key, dx, stacked, y?, col?, row? }], spineDx } for every drawn parent, filled bottom-up.
  const info = new Map();

  function columnUnit(keys, twoCols, depth) {
    const rows = twoCols ? Math.ceil(keys.length / 2) : keys.length;
    const top = bandTop(depth);
    const members = keys.map((key, i) => {
      const col = twoCols && i >= rows ? 1 : 0;
      const row = col ? i - rows : i;
      const dx = twoCols ? (col ? spineInset + W / 2 : -spineInset - W / 2) : 0;
      return { key, dx, y: top + row * (H + stackGap), col, row };
    });
    const bottom = top + rows * H + (rows - 1) * stackGap;
    const bands = bandAt(bottom - 1e-6) - depth + 1;
    const l = twoCols ? -spineInset - W : -W / 2 - spineInset;
    const r = twoCols ? spineInset + W : W / 2;
    return {
      cont: { l: new Array(bands).fill(l), r: new Array(bands).fill(r) },
      drop: twoCols ? 0 : -W / 2 - spineInset,
      members,
    };
  }

  function lay(id, depth) {
    const w = depth === 0 ? rootW : W;
    const p = plan(id);
    if (!p) return { l: [-w / 2], r: [w / 2] };
    const units = [];
    if (p.column.length) units.push(columnUnit(p.column, p.twoCols, depth + 1));
    for (const key of p.others) {
      const cont = roleKeys.has(key) ? { l: [-W / 2], r: [W / 2] } : lay(key, depth + 1);
      units.push({ cont, drop: 0, key });
    }
    const pos = pack(
      units.map((u) => u.cont),
      hGap,
    );
    const mid = (pos[0] + pos[pos.length - 1]) / 2;
    const kids = [];
    let busL = Infinity;
    let busR = -Infinity;
    const l = [0];
    const r = [0];
    units.forEach((u, i) => {
      const base = pos[i] - mid;
      busL = Math.min(busL, base + u.drop);
      busR = Math.max(busR, base + u.drop);
      if (u.members) for (const m of u.members) kids.push({ ...m, dx: base + m.dx, stacked: true });
      else kids.push({ key: u.key, dx: base, stacked: false });
      const { l: cl, r: cr } = u.cont;
      for (let b = 0; b < cl.length; b++) {
        if (b + 1 < l.length) {
          l[b + 1] = Math.min(l[b + 1], cl[b] + base);
          r[b + 1] = Math.max(r[b + 1], cr[b] + base);
        } else {
          l.push(cl[b] + base);
          r.push(cr[b] + base);
        }
      }
    });
    l[0] = Math.min(-w / 2, busL);
    r[0] = Math.max(w / 2, busR);
    info.set(id, { kids, spineDx: p.column.length ? pos[0] - mid + units[0].drop : null });
    return { l, r };
  }

  const boxes = new Map();
  const edges = [];
  const groups = [];
  const spines = [];

  // Which roots form trees and which go to the "No manager set" group.
  const forest = [];
  const unassigned = [];
  for (const id of tree.roots) {
    if (tree.roots.length > 1 && !tree.children.has(id) && !rolesByAnchor.has(id)) unassigned.push(id);
    else forest.push(id);
  }

  let cursor = 0;
  for (const root of forest) {
    const cont = lay(root, 0);
    const minL = Math.min(...cont.l);
    const maxR = Math.max(...cont.r);
    const cx = cursor - minL;
    cursor = cx + maxR + forestGap;
    boxes.set(root, { x: Math.round(cx - rootW / 2), y: 0, w: rootW, h: rootH, depth: 0, kind: 'person', stacked: false });
    const stack = [[root, cx, 0]];
    while (stack.length) {
      const [id, pcx, d] = stack.pop();
      const inf = info.get(id);
      if (!inf) continue;
      const y = bandTop(d + 1);
      let firstStacked = null;
      for (const k of inf.kids) {
        const kcx = pcx + k.dx;
        const kind = roleKeys.has(k.key) ? 'role' : 'person';
        const box = { x: Math.round(kcx - W / 2), y: k.stacked ? k.y : y, w: W, h: H, depth: d + 1, kind, stacked: k.stacked };
        if (k.stacked) {
          box.col = k.col;
          box.row = k.row;
          if (!firstStacked) firstStacked = box;
        }
        boxes.set(k.key, box);
        if (kind === 'person' && info.has(k.key)) stack.push([k.key, kcx, d + 1]);
      }
      const edge = { parent: id, children: inf.kids.map((k) => k.key), stacked: inf.spineDx != null };
      if (firstStacked) {
        const twoCols = inf.kids.some((k) => k.stacked && k.col === 1);
        edge.spineX = twoCols ? firstStacked.x + W + spineInset : firstStacked.x - spineInset;
        spines.push(edge.spineX);
      }
      edges.push(edge);
    }
  }
  if (!forest.length) cursor = 0;

  function grid(id, keys, kindOf) {
    if (!keys.length) return;
    const cols = Math.min(keys.length, Math.max(1, Math.ceil(Math.sqrt(keys.length))));
    const rows = Math.ceil(keys.length / cols);
    const gx = cursor;
    keys.forEach((key, i) => {
      const c = i % cols;
      const r = Math.floor(i / cols);
      boxes.set(key, {
        x: gx + groupPad + c * (W + hGap),
        y: groupHeader + r * (H + hGap),
        w: W,
        h: H,
        depth: 0,
        kind: kindOf(key),
        stacked: false,
      });
    });
    const w = 2 * groupPad + cols * W + (cols - 1) * hGap;
    const h = groupHeader + rows * H + (rows - 1) * hGap + groupPad;
    groups.push({ id, label: GROUP_LABELS[id], x: gx, y: 0, w, h });
    cursor = gx + w + forestGap;
  }
  grid('unassigned', unassigned, () => 'person');
  grid(
    'open-roles',
    loose.map((r) => roleKey(r.id)),
    () => 'role',
  );

  // Bounds: every card, group frame and column spine. Shift so the top-left is the origin.
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  const take = (x, y, w, h) => {
    x0 = Math.min(x0, x);
    y0 = Math.min(y0, y);
    x1 = Math.max(x1, x + w);
    y1 = Math.max(y1, y + h);
  };
  for (const b of boxes.values()) take(b.x, b.y, b.w, b.h);
  for (const g of groups) take(g.x, g.y, g.w, g.h);
  for (const s of spines) {
    x0 = Math.min(x0, s);
    x1 = Math.max(x1, s);
  }
  if (x0 === Infinity) return { boxes, edges, groups, bounds: { x: 0, y: 0, w: 0, h: 0 }, opts: o };
  if (x0 !== 0 || y0 !== 0) {
    for (const b of boxes.values()) {
      b.x -= x0;
      b.y -= y0;
    }
    for (const g of groups) {
      g.x -= x0;
      g.y -= y0;
    }
    for (const e of edges) if (e.spineX != null) e.spineX -= x0;
  }
  return { boxes, edges, groups, bounds: { x: 0, y: 0, w: x1 - x0, h: y1 - y0 }, opts: o };
}
