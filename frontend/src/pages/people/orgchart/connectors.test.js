import { describe, expect, it } from 'vitest';
import { connectorPaths, fmt } from './connectors';
import { makeFixture, makeOpenRoles, mulberry32 } from './fixture';
import { LAYOUT_DEFAULTS as D, layoutForest } from './layout';
import { buildTree, expandToLevel } from './tree';

/** Each command of a path with the pen position after it, and the curve control points. */
function walk(d) {
  const steps = [];
  let x = 0;
  let y = 0;
  for (const [, cmd, args] of d.matchAll(/([A-Za-z])([^A-Za-z]*)/g)) {
    const v = args.trim() ? args.trim().split(/\s+/).map(Number) : [];
    let ctrl = null;
    if (cmd === 'M') [x, y] = v;
    else if (cmd === 'V') y = v[0];
    else if (cmd === 'H') x = v[0];
    else if (cmd === 'Q') {
      ctrl = { x: v[0], y: v[1] };
      [x, y] = [v[2], v[3]];
    } else throw new Error(`unexpected command ${cmd}`);
    steps.push({ cmd, x, y, ctrl, args: v });
  }
  return steps;
}

const has = (steps, p) => steps.some((s) => Math.abs(s.x - p.x) < 0.01 && Math.abs(s.y - p.y) < 0.01);
const person = (id, manager_id = null) => ({ id, name_en: id, manager_id });

function chart(nodes, expanded, opts) {
  const t = buildTree(nodes);
  const layout = layoutForest(t, expanded ?? expandToLevel(t, Infinity), opts);
  return { t, layout, paths: connectorPaths(layout) };
}

function expectTouching(layout, paths) {
  expect(paths).toHaveLength(layout.edges.length);
  for (const p of paths) {
    expect(p.d).not.toMatch(/NaN|Infinity|undefined/);
    const steps = walk(p.d);
    for (const s of steps) for (const n of s.args) expect(Number.isFinite(n)).toBe(true);
    const P = layout.boxes.get(p.parent);
    expect(steps[0]).toMatchObject({ cmd: 'M', x: P.x + P.w / 2, y: P.y + P.h });
    for (const k of p.children) {
      const b = layout.boxes.get(k);
      if (!b.stacked) expect(has(steps, { x: b.x + b.w / 2, y: b.y }), `${p.parent} -> ${k}`).toBe(true);
      else {
        const cy = b.y + b.h / 2;
        expect(has(steps, { x: b.x, y: cy }) || has(steps, { x: b.x + b.w, y: cy }), `${p.parent} -> ${k}`).toBe(true);
      }
    }
  }
}

describe('connectorPaths', () => {
  it('draws a straight line to a report straight below', () => {
    const { layout, paths } = chart([person('m'), person('a', 'm')]);
    const m = layout.boxes.get('m');
    const a = layout.boxes.get('a');
    const x = m.x + m.w / 2;
    expect(paths).toEqual([{ parent: 'm', d: `M${x} ${m.y + m.h}V${(m.y + m.h + a.y) / 2}V${a.y}`, children: ['a'] }]);
  });

  it('draws one path per manager, ending at every report and rounding its corners', () => {
    const nodes = [person('m'), person('a', 'm'), person('b', 'm'), person('c', 'm')];
    const { layout, paths } = chart(nodes);
    expect(paths).toHaveLength(1);
    expectTouching(layout, paths);
    const steps = walk(paths[0].d);
    // Two outer corners, and the trunk turning both ways.
    expect(steps.filter((s) => s.cmd === 'Q')).toHaveLength(4);
    // The middle report meets the bus at a plain T.
    const b = layout.boxes.get('b');
    expect(paths[0].d).toContain(`V${b.y}`);
  });

  it('keeps corner radii within radius, |dx| / 2 and gap / 4', () => {
    const { layout } = chart([person('m'), person('a', 'm'), person('b', 'm')]);
    for (const radius of [0, 4, 10, 40, 400]) {
      const custom = connectorPaths(layout, { radius });
      const steps = walk(custom[0].d);
      const gap = D.vGap;
      for (let i = 0; i < steps.length; i++) {
        const s = steps[i];
        if (s.cmd !== 'Q') continue;
        const from = steps[i - 1];
        const r = Math.max(Math.abs(s.x - from.x), Math.abs(s.y - from.y));
        expect(r).toBeLessThanOrEqual(Math.min(radius, gap / 4) + 1e-9);
        // A quarter turn: the control point is the corner.
        expect(s.ctrl.x === from.x || s.ctrl.x === s.x).toBe(true);
        expect(s.ctrl.y === from.y || s.ctrl.y === s.y).toBe(true);
      }
    }
  });

  it('runs a spine down a stacked column with a tick into each card', () => {
    const nodes = [person('m'), person('s', 'm'), person('s1', 's')];
    for (let i = 0; i < 5; i++) nodes.push(person(`l${i}`, 'm'));
    const { layout, paths } = chart(nodes);
    expectTouching(layout, paths);
    const e = layout.edges.find((x) => x.parent === 'm');
    const p = paths.find((x) => x.parent === 'm');
    const steps = walk(p.d);
    // The spine stays on x = spineX from the bus down to the last card's middle.
    const last = layout.boxes.get('l4');
    expect(steps.some((s) => s.cmd === 'V' && s.x === e.spineX && s.y > last.y)).toBe(true);
    for (let i = 0; i < 5; i++) {
      const b = layout.boxes.get(`l${i}`);
      const tick = steps.find((s) => s.cmd === 'H' && s.x === b.x && s.y === b.y + b.h / 2);
      expect(tick).toBeTruthy();
    }
  });

  it('ticks both ways from a spine between two columns', () => {
    const nodes = [person('m')];
    for (let i = 0; i < 12; i++) nodes.push(person(`l${String(i).padStart(2, '0')}`, 'm'));
    const { layout, paths } = chart(nodes);
    expectTouching(layout, paths);
    const steps = walk(paths[0].d);
    const col0 = [...layout.boxes.values()].filter((b) => b.stacked && b.col === 0);
    const col1 = [...layout.boxes.values()].filter((b) => b.stacked && b.col === 1);
    for (const b of col0) expect(has(steps, { x: b.x + b.w, y: b.y + b.h / 2 })).toBe(true);
    for (const b of col1) expect(has(steps, { x: b.x, y: b.y + b.h / 2 })).toBe(true);
    // The manager sits on the spine, so the trunk runs straight into it.
    const m = layout.boxes.get('m');
    expect(layout.edges[0].spineX).toBe(m.x + m.w / 2);
  });

  it('never produces NaN and always touches the cards, across many charts', () => {
    for (let seed = 1; seed <= 30; seed++) {
      const rand = mulberry32(seed);
      const nodes = makeFixture(50 + Math.floor(rand() * 900), seed, { maxDepth: 3 + Math.floor(rand() * 9) });
      const t = buildTree(nodes);
      const open = new Set([...t.children.keys()].filter(() => rand() < 0.8));
      const layout = layoutForest(t, open, { openRoles: makeOpenRoles(nodes, 8, seed) });
      expectTouching(layout, connectorPaths(layout, { radius: rand() * 30 }));
    }
  });

  it('returns nothing for a chart with no lines', () => {
    expect(connectorPaths(layoutForest(buildTree([]), new Set()))).toEqual([]);
    expect(connectorPaths(layoutForest(buildTree([person('a'), person('b')]), new Set()))).toEqual([]);
    expect(connectorPaths(null)).toEqual([]);
  });

  it('formats numbers compactly and safely', () => {
    expect(fmt(1.23456)).toBe('1.23');
    expect(fmt(-0)).toBe('0');
    expect(fmt(-0.001)).toBe('0');
    expect(fmt(NaN)).toBe('0');
    expect(fmt(Infinity)).toBe('0');
    expect(fmt(120)).toBe('120');
  });
});
