import { describe, expect, it } from 'vitest';
import { makeCuller } from './camera';
import { connectorPaths } from './connectors';
import { makeFixture, makeOpenRoles, mulberry32 } from './fixture';
import { childrenInOrder, LAYOUT_DEFAULTS, layoutForest, roleKey } from './layout';
import { buildTree, expandToLevel, hiddenCount, visibleIds } from './tree';

const D = LAYOUT_DEFAULTS;

/** A random forest: 1–`maxRoots` roots, a shape picked per forest (wide, deep or mixed), depth at most `maxDepth`. */
function randomForest(rand, n, maxDepth = 12) {
  const nodes = [];
  const depth = [];
  const roots = 1 + Math.floor(rand() * rand() * 5);
  const shape = rand();
  const wideBoss = Math.floor(rand() * Math.max(1, Math.min(n, 20)));
  for (let i = 0; i < n; i++) {
    let p = null;
    if (i >= roots && rand() > 0.01) {
      let j;
      const r = rand();
      if (shape < 0.3) j = r < 0.5 ? Math.min(wideBoss, i - 1) : Math.floor(rand() * Math.min(i, 8));
      else if (shape < 0.6) j = Math.max(0, i - 1 - Math.floor(rand() * 3));
      else j = r < 0.2 ? Math.min(wideBoss, i - 1) : Math.floor(rand() * i);
      while (depth[j] >= maxDepth) j = nodes[j].manager_id == null ? j : Number(nodes[j].manager_id.slice(1));
      if (depth[j] < maxDepth) p = j;
    }
    depth.push(p == null ? 0 : depth[p] + 1);
    nodes.push({ id: `n${i}`, name_en: `Person ${(i * 7919) % 10007}`, manager_id: p == null ? null : `n${p}`, designation: 'Officer' });
  }
  return nodes;
}

function randomExpanded(rand, tree) {
  const mode = rand();
  if (mode < 0.35) return expandToLevel(tree, Infinity);
  if (mode < 0.6) return expandToLevel(tree, 1 + Math.floor(rand() * 4));
  const out = new Set();
  for (const id of tree.children.keys()) if (rand() < 0.75) out.add(id);
  return out;
}

function randomRoles(rand, nodes) {
  const count = Math.floor(rand() * 12);
  const roles = [];
  for (let i = 0; i < count; i++) {
    const r = rand();
    const anchor = r < 0.15 ? null : r < 0.2 ? 'missing' : nodes[Math.floor(rand() * nodes.length)]?.id;
    roles.push({ id: `r${i}`, title: 'Open', open: 1, anchor_id: anchor ?? null });
  }
  return roles;
}

const overlaps = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** Pairs of overlapping boxes, by a sweep over x. */
function findOverlaps(boxes) {
  const list = [...boxes].sort((a, b) => a[1].x - b[1].x);
  const bad = [];
  for (let i = 0; i < list.length; i++) {
    const [ka, a] = list[i];
    for (let j = i + 1; j < list.length && list[j][1].x < a.x + a.w; j++) {
      if (overlaps(a, list[j][1])) bad.push([ka, list[j][0]]);
    }
  }
  return bad;
}

/** Straight segments of a path (H and V moves; curves are left out). */
function segments(d) {
  const out = [];
  let x = 0;
  let y = 0;
  for (const [, cmd, args] of d.matchAll(/([MVHQ])([^MVHQ]*)/g)) {
    const v = args.trim().split(/\s+/).map(Number);
    if (cmd === 'M') [x, y] = v;
    else if (cmd === 'V') {
      out.push({ x0: x, y0: Math.min(y, v[0]), x1: x, y1: Math.max(y, v[0]) });
      y = v[0];
    } else if (cmd === 'H') {
      out.push({ x0: Math.min(x, v[0]), y0: y, x1: Math.max(x, v[0]), y1: y });
      x = v[0];
    } else [x, y] = [v[2], v[3]];
  }
  return out;
}

/** No straight connector segment passes through the inside of a card. */
function expectClearConnectors(layout) {
  const cull = makeCuller(layout.boxes, 256);
  for (const p of connectorPaths(layout)) {
    for (const s of segments(p.d)) {
      const rect = { x: s.x0 - 1, y: s.y0 - 1, w: s.x1 - s.x0 + 2, h: s.y1 - s.y0 + 2 };
      for (const k of cull(rect)) {
        const b = layout.boxes.get(k);
        const crossesX = s.x0 === s.x1 ? b.x < s.x0 && s.x0 < b.x + b.w : s.x0 < b.x + b.w && b.x < s.x1;
        const crossesY = s.y0 === s.y1 ? b.y < s.y0 && s.y0 < b.y + b.h : s.y0 < b.y + b.h && b.y < s.y1;
        expect(crossesX && crossesY, `${p.parent} crosses ${k}`).toBe(false);
      }
    }
  }
}

function firstAnchor(layout, e) {
  const kids = e.children.map((k) => layout.boxes.get(k));
  if (!e.stacked) return kids[0].x + kids[0].w / 2;
  const two = kids.some((b) => b.stacked && b.col === 1);
  const top = kids.find((b) => b.stacked);
  return two ? e.spineX : top.x + top.w / 2;
}

function checkLayout(tree, expanded, layout, roles) {
  const { boxes, edges, groups, bounds } = layout;
  // No overlaps among cards, nor between groups and cards outside them.
  expect(findOverlaps(boxes)).toEqual([]);
  // Cards side by side keep at least hGap between them (a pixel less for rounding).
  const widened = new Map([...boxes].map(([k, b]) => [k, { ...b, x: b.x - (D.hGap - 1) / 2, w: b.w + D.hGap - 1 }]));
  expect(findOverlaps(widened)).toEqual([]);
  for (const g of groups) {
    for (const [, b] of boxes) {
      const inside = b.x >= g.x && b.y >= g.y && b.x + b.w <= g.x + g.w && b.y + b.h <= g.y + g.h;
      if (!inside) expect(overlaps(b, g)).toBe(false);
    }
  }
  for (let i = 0; i < groups.length; i++) for (let j = i + 1; j < groups.length; j++) expect(overlaps(groups[i], groups[j])).toBe(false);

  // Exactly the drawn people (plus the role ghosts) have boxes.
  const people = [...boxes].filter(([, b]) => b.kind === 'person').map(([k]) => k);
  expect(new Set(people)).toEqual(new Set(visibleIds(tree, expanded)));
  for (const r of tree.roots) {
    const drawnBelow = visibleIds({ ...tree, roots: [r] }, expanded).length - 1;
    expect(drawnBelow + hiddenCount(tree, expanded, r)).toBe(tree.size.get(r));
  }

  // Bounds are tight and hold everything.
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
  for (const e of edges) if (e.spineX != null) take(e.spineX, y0, 0, 0);
  expect({ x0, y0, x1, y1 }).toEqual({ x0: bounds.x, y0: bounds.y, x1: bounds.x + bounds.w, y1: bounds.y + bounds.h });

  const parents = new Set(edges.map((e) => e.parent));
  const isLeaf = (k) => !parents.has(k) && !tree.children.has(k);
  for (const e of edges) {
    const P = boxes.get(e.parent);
    const kids = e.children.map((k) => boxes.get(k));
    expect(kids.every(Boolean)).toBe(true);
    // Centred over the first and last unit.
    const nonStacked = kids.filter((b) => !b.stacked);
    const first = firstAnchor(layout, e);
    const last = nonStacked.length ? nonStacked[nonStacked.length - 1].x + D.nodeW / 2 : first;
    expect(Math.abs(P.x + P.w / 2 - (first + last) / 2)).toBeLessThanOrEqual(1);
    // Stacking: leaves in a column when there are enough of them, everyone else beside it.
    const leaves = e.children.filter(isLeaf);
    const stacked = kids.filter((b) => b.stacked);
    if (leaves.length >= D.stackMin) {
      expect(e.stacked).toBe(true);
      expect(stacked.length).toBe(leaves.length);
      const two = leaves.length > D.stackTwoCols;
      expect(stacked.some((b) => b.col === 1)).toBe(two);
      const right = Math.max(...stacked.map((b) => b.x + b.w));
      for (const b of nonStacked) expect(b.x).toBeGreaterThanOrEqual(right + D.hGap - 1);
    } else {
      expect(e.stacked).toBe(false);
      expect(stacked).toEqual([]);
    }
    // Ordinary reports sit one level below their manager.
    for (const b of nonStacked) expect(b.y).toBe(P.y + P.h + D.vGap);
  }
  for (const r of roles) {
    const b = boxes.get(roleKey(r.id));
    if (b) expect(b.kind).toBe('role');
  }
}

describe('layoutForest on random forests', () => {
  it('never overlaps, stacks and centres correctly, across 200 seeded forests', () => {
    let total = 0;
    for (let seed = 1; seed <= 200; seed++) {
      const rand = mulberry32(seed * 101);
      const n = seed % 25 === 0 ? 2000 : 1 + Math.floor(rand() * rand() * 2000);
      const nodes = randomForest(rand, n);
      const tree = buildTree(nodes);
      const expanded = randomExpanded(rand, tree);
      const roles = rand() < 0.5 ? randomRoles(rand, nodes) : [];
      const layout = layoutForest(tree, expanded, { openRoles: roles });
      checkLayout(tree, expanded, layout, roles);
      total += layout.boxes.size;
    }
    expect(total).toBeGreaterThan(20000);
  });

  it('keeps connector lines clear of every card', () => {
    for (let seed = 1; seed <= 40; seed++) {
      const rand = mulberry32(seed * 7 + 3);
      const nodes = randomForest(rand, 1 + Math.floor(rand() * 600));
      const tree = buildTree(nodes);
      const layout = layoutForest(tree, randomExpanded(rand, tree), { openRoles: randomRoles(rand, nodes) });
      expectClearConnectors(layout);
    }
  });

  it('keeps a bus clear of the bottom of a tall column beside it', () => {
    // U's six stacked reports end low in the band where P sits; P's wide team pulls its bus left under that column.
    const person = (id, manager_id = null) => ({ id, name_en: id, manager_id });
    const nodes = [person('r'), person('u', 'r'), person('s', 'r'), person('a', 's'), person('b', 'a'), person('c', 'b')];
    nodes.push(person('p', 'c'));
    for (let i = 0; i < 6; i++) nodes.push(person(`u${i}`, 'u'));
    for (let i = 0; i < 5; i++) nodes.push(person(`k${i}`, 'p'), person(`g${i}`, `k${i}`));
    const tree = buildTree(nodes);
    const layout = layoutForest(tree, expandToLevel(tree, Infinity));
    const lastCard = layout.boxes.get('u5');
    const P = layout.boxes.get('p');
    expect(lastCard.y + lastCard.h).toBeGreaterThan(P.y + P.h + D.vGap / 2);
    expectClearConnectors(layout);
  });

  it('is deterministic and does not depend on the order of the input', () => {
    const rand = mulberry32(42);
    const nodes = randomForest(rand, 800);
    const shuffled = [...nodes];
    for (let i = shuffled.length - 1; i > 0; i--) {
      const j = Math.floor(rand() * (i + 1));
      [shuffled[i], shuffled[j]] = [shuffled[j], shuffled[i]];
    }
    const a = buildTree(nodes);
    const b = buildTree(shuffled);
    const ser = (l) => JSON.stringify({ boxes: [...l.boxes].sort(), edges: l.edges, groups: l.groups, bounds: l.bounds });
    const la = layoutForest(a, expandToLevel(a, Infinity));
    expect(ser(layoutForest(a, expandToLevel(a, Infinity)))).toBe(ser(la));
    expect(ser(layoutForest(b, expandToLevel(b, Infinity)))).toBe(ser(la));
  });
});

describe('layoutForest shapes', () => {
  const person = (id, manager_id = null) => ({ id, name_en: id, manager_id });

  it('lays out nothing for an empty chart', () => {
    const l = layoutForest(buildTree([]), new Set());
    expect(l.boxes.size).toBe(0);
    expect(l.edges).toEqual([]);
    expect(l.groups).toEqual([]);
    expect(l.bounds).toEqual({ x: 0, y: 0, w: 0, h: 0 });
  });

  it('draws a lone person as a root card at the origin', () => {
    const l = layoutForest(buildTree([person('a')]), new Set());
    expect(l.boxes.get('a')).toEqual({ x: 0, y: 0, w: D.rootW, h: D.rootH, depth: 0, kind: 'person', stacked: false });
    expect(l.bounds).toEqual({ x: 0, y: 0, w: D.rootW, h: D.rootH });
    expect(l.groups).toEqual([]);
  });

  it('centres a manager over a few reports, which are spaced by hGap', () => {
    const t = buildTree([person('m'), person('a', 'm'), person('b', 'm'), person('c', 'm')]);
    const l = layoutForest(t, new Set(['m']));
    const [a, b, c] = ['a', 'b', 'c'].map((k) => l.boxes.get(k));
    expect(b.x - (a.x + a.w)).toBe(D.hGap);
    expect(c.x - (b.x + b.w)).toBe(D.hGap);
    const m = l.boxes.get('m');
    expect(m.x + m.w / 2).toBe(b.x + b.w / 2);
    expect(a.y).toBe(D.rootH + D.vGap);
    expect(l.edges).toEqual([{ parent: 'm', children: ['a', 'b', 'c'], stacked: false }]);
  });

  it('stacks four or more leaves in one column under the manager, with sub-managers to the right', () => {
    const nodes = [person('m'), person('s', 'm'), person('s1', 's')];
    for (const k of ['l1', 'l2', 'l3', 'l4', 'l5']) nodes.push(person(k, 'm'));
    const t = buildTree(nodes);
    const l = layoutForest(t, new Set(['m', 's']));
    const col = ['l1', 'l2', 'l3', 'l4', 'l5'].map((k) => l.boxes.get(k));
    col.forEach((b, i) => {
      expect(b).toMatchObject({ stacked: true, col: 0, row: i, x: col[0].x, y: D.rootH + D.vGap + i * (D.nodeH + D.stackGap) });
    });
    const e = l.edges.find((x) => x.parent === 'm');
    expect(e.children).toEqual(['l1', 'l2', 'l3', 'l4', 'l5', 's']);
    expect(e.stacked).toBe(true);
    expect(e.spineX).toBe(col[0].x - D.spineInset);
    const s = l.boxes.get('s');
    expect(s.x).toBeGreaterThanOrEqual(col[0].x + D.nodeW + D.hGap);
    expect(s.y).toBe(D.rootH + D.vGap);
    // s1 is below s and clear of the tall column.
    const s1 = l.boxes.get('s1');
    expect(s1.y).toBe(s.y + D.nodeH + D.vGap);
    expect(s1.x).toBeGreaterThanOrEqual(col[0].x + D.nodeW + D.hGap);
    // Manager centred between the column's centre and s.
    const m = l.boxes.get('m');
    expect(m.x + m.w / 2).toBeCloseTo((col[0].x + D.nodeW / 2 + s.x + D.nodeW / 2) / 2, 0);
  });

  it('keeps three leaves side by side (below stackMin)', () => {
    const t = buildTree([person('m'), person('a', 'm'), person('b', 'm'), person('c', 'm')]);
    const l = layoutForest(t, new Set(['m']));
    expect([...l.boxes.values()].some((b) => b.stacked)).toBe(false);
  });

  it('uses two columns either side of the spine above stackTwoCols', () => {
    const nodes = [person('m')];
    for (let i = 0; i < 11; i++) nodes.push(person(`l${String(i).padStart(2, '0')}`, 'm'));
    const l = layoutForest(buildTree(nodes), new Set(['m']));
    const col0 = [...l.boxes.values()].filter((b) => b.stacked && b.col === 0);
    const col1 = [...l.boxes.values()].filter((b) => b.stacked && b.col === 1);
    expect(col0.length).toBe(6);
    expect(col1.length).toBe(5);
    const e = l.edges[0];
    expect(e.spineX - (col0[0].x + D.nodeW)).toBe(D.spineInset);
    expect(col1[0].x - e.spineX).toBe(D.spineInset);
    // Column-major order and the manager centred on the spine.
    expect(e.children.slice(0, 6).every((k) => l.boxes.get(k).col === 0)).toBe(true);
    const m = l.boxes.get('m');
    expect(m.x + m.w / 2).toBe(e.spineX);
    // Exactly stackTwoCols leaves stay in one column.
    const ten = layoutForest(buildTree(nodes.slice(0, 11)), new Set(['m']));
    expect([...ten.boxes.values()].some((b) => b.col === 1)).toBe(false);
  });

  it('does not stack a collapsed manager among the leaves', () => {
    const nodes = [person('m'), person('x', 'm'), person('x1', 'x')];
    for (const k of ['a', 'b', 'c', 'd']) nodes.push(person(k, 'm'));
    const l = layoutForest(buildTree(nodes), new Set(['m']));
    expect(l.boxes.get('x').stacked).toBe(false);
    expect(l.boxes.has('x1')).toBe(false);
    expect(l.boxes.get('a').stacked).toBe(true);
  });

  it('places roots side by side forestGap apart and groups the people with no manager', () => {
    const nodes = [
      person('a'),
      person('a1', 'a'),
      person('b'),
      person('b1', 'b'),
      person('b2', 'b'),
      person('o1'),
      person('o2'),
      person('o3'),
    ];
    const t = buildTree(nodes);
    const l = layoutForest(t, expandToLevel(t, Infinity));
    const B = l.boxes.get('b');
    const A = l.boxes.get('a');
    expect(B.x).toBeLessThan(A.x); // the bigger team first
    const bRight = Math.max(l.boxes.get('b2').x + D.nodeW, B.x + B.w);
    expect(A.x).toBeGreaterThanOrEqual(bRight + D.forestGap);
    expect(l.groups).toHaveLength(1);
    const g = l.groups[0];
    expect(g).toMatchObject({ id: 'unassigned', label: 'No manager set', y: 0 });
    for (const o of ['o1', 'o2', 'o3']) {
      const b = l.boxes.get(o);
      expect(b).toMatchObject({ w: D.nodeW, h: D.nodeH, depth: 0, kind: 'person' });
      expect(b.x).toBeGreaterThanOrEqual(g.x);
      expect(b.x + b.w).toBeLessThanOrEqual(g.x + g.w);
      expect(b.y).toBeGreaterThanOrEqual(g.y + D.groupHeader);
    }
    expect(g.x).toBeGreaterThanOrEqual(A.x + A.w + D.forestGap);
  });

  it('keeps a single root with no reports as a tree, not a group', () => {
    const l = layoutForest(buildTree([person('a')]), new Set());
    expect(l.groups).toEqual([]);
  });

  it('draws open roles as leaf reports of their anchor, counting toward the stack', () => {
    const nodes = [person('m'), person('a', 'm'), person('b', 'm'), person('c', 'm'), person('leaf', 'a')];
    const t = buildTree(nodes);
    const openRoles = [
      { id: 'r1', title: 'Engineer', anchor_id: 'm' },
      { id: 'r2', title: 'Clerk', anchor_id: 'b' },
      { id: 'r3', title: 'Driver', anchor_id: null },
      { id: 'r4', title: 'Cook', anchor_id: 'gone' },
      { id: 'r5', title: 'Hidden', anchor_id: 'leaf' },
    ];
    const l = layoutForest(t, new Set(['m']), { openRoles });
    // m: c and the ghost r1 are leaves; b now has a ghost of its own, so it is not a leaf (2 leaves: no stack).
    expect(l.boxes.get('role:r1')).toMatchObject({ kind: 'role', depth: 1 });
    expect(l.boxes.get('role:r2')).toMatchObject({ kind: 'role', depth: 2 });
    expect(l.edges.find((e) => e.parent === 'b').children).toEqual(['role:r2']);
    // a is collapsed, so leaf and its role are not drawn.
    expect(l.boxes.has('role:r5')).toBe(false);
    // No anchor, or an anchor not in the chart: the open roles group.
    const g = l.groups.find((x) => x.id === 'open-roles');
    expect(g.label).toBe('Open roles');
    for (const k of ['role:r3', 'role:r4']) expect(l.boxes.get(k)).toMatchObject({ kind: 'role', depth: 0 });
    // With three leaf reports and one ghost, the manager's leaves stack.
    const t2 = buildTree([person('m'), person('a', 'm'), person('b', 'm'), person('c', 'm')]);
    const l2 = layoutForest(t2, new Set(['m']), { openRoles: [{ id: 'r', anchor_id: 'm' }] });
    expect(l2.boxes.get('role:r')).toMatchObject({ stacked: true, row: 3 });
  });

  it('shows the roles of someone with no reports even though nobody expanded them', () => {
    const t = buildTree([person('m'), person('a', 'm')]);
    const l = layoutForest(t, new Set(['m']), { openRoles: [{ id: 'r', anchor_id: 'a' }] });
    expect(l.boxes.get('role:r').y).toBe(l.boxes.get('a').y + D.nodeH + D.vGap);
  });

  it('hides the descendants of a collapsed manager', () => {
    const nodes = makeFixture(300, 5);
    const t = buildTree(nodes);
    const all = expandToLevel(t, Infinity);
    const victim = [...t.children.keys()].find((id) => t.depth.get(id) === 1);
    const closed = new Set(all);
    closed.delete(victim);
    const l = layoutForest(t, closed);
    expect(l.boxes.has(victim)).toBe(true);
    const stack = [...t.children.get(victim)];
    while (stack.length) {
      const id = stack.pop();
      expect(l.boxes.has(id)).toBe(false);
      stack.push(...(t.children.get(id) ?? []));
    }
    expect(l.boxes.size).toBe(t.byId.size - t.size.get(victim));
  });

  it('takes custom sizes and gaps', () => {
    const t = buildTree([person('m'), person('a', 'm'), person('b', 'm')]);
    const l = layoutForest(t, new Set(['m']), { nodeW: 100, nodeH: 50, rootW: 120, rootH: 60, hGap: 10, vGap: 30 });
    expect(l.boxes.get('a')).toMatchObject({ w: 100, h: 50, y: 90 });
    expect(l.boxes.get('b').x - l.boxes.get('a').x).toBe(110);
  });

  it('lists the children in drawing order for a manager about to be opened', () => {
    const nodes = [person('m'), person('s', 'm'), person('s1', 's')];
    for (const k of ['l1', 'l2', 'l3', 'l4']) nodes.push(person(k, 'm'));
    const t = buildTree(nodes);
    expect(t.children.get('m')[0]).toBe('s');
    expect(childrenInOrder(t, new Set(['m']), 'm')).toEqual(['l1', 'l2', 'l3', 'l4', 's']);
    expect(childrenInOrder(t, new Set(), 'm')).toEqual([]);
  });
});

describe('layoutForest performance', () => {
  it('lays out 2,000 people in well under 50 ms', () => {
    const nodes = makeFixture(2000, 7);
    const t = buildTree(nodes);
    const expanded = expandToLevel(t, Infinity);
    const openRoles = makeOpenRoles(nodes, 20, 7);
    layoutForest(t, expanded, { openRoles });
    const times = [];
    for (let i = 0; i < 7; i++) {
      const t0 = performance.now();
      layoutForest(t, expanded, { openRoles });
      times.push(performance.now() - t0);
    }
    times.sort((a, b) => a - b);
    expect(times[3]).toBeLessThan(50);
  });
});
