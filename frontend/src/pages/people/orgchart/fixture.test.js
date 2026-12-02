import { describe, expect, it } from 'vitest';
import { makeFixture, makeOpenRoles, mulberry32 } from './fixture';
import { buildTree } from './tree';

describe('mulberry32', () => {
  it('is seeded, repeatable and in [0, 1)', () => {
    const a = mulberry32(7);
    const b = mulberry32(7);
    const xs = Array.from({ length: 1000 }, () => a());
    expect(xs).toEqual(Array.from({ length: 1000 }, () => b()));
    expect(xs.every((x) => x >= 0 && x < 1)).toBe(true);
    expect(mulberry32(8)()).not.toBe(xs[0]);
    const mean = xs.reduce((s, x) => s + x, 0) / xs.length;
    expect(Math.abs(mean - 0.5)).toBeLessThan(0.05);
  });
});

describe('makeFixture', () => {
  it('gives the same company for the same seed and a different one for another', () => {
    expect(makeFixture(500, 3)).toEqual(makeFixture(500, 3));
    expect(makeFixture(500, 4)).not.toEqual(makeFixture(500, 3));
    expect(makeFixture(0)).toEqual([]);
    expect(makeFixture(1)).toHaveLength(1);
  });

  it('produces API-shaped nodes', () => {
    const nodes = makeFixture(200, 1);
    const keys = [
      'id',
      'name_en',
      'designation',
      'functional_title',
      'has_avatar',
      'unit_name',
      'org_unit_id',
      'branch_id',
      'branch_name',
      'manager_id',
      'parent_id',
      'is_head',
      'head_of',
      'head_acting',
      'temp_assignment',
    ];
    const ids = new Set(nodes.map((n) => n.id));
    expect(ids.size).toBe(200);
    for (const n of nodes) {
      expect(Object.keys(n).sort()).toEqual([...keys].sort());
      expect(typeof n.id).toBe('string');
      expect(n.name_en).toMatch(/^\S+ \S+$/);
      expect(n.designation).toBeTruthy();
      expect(n.parent_id).toBe(n.manager_id);
      if (n.manager_id) expect(ids.has(n.manager_id)).toBe(true);
    }
  });

  it('mixes wide teams, deep chains, a second tree and a few people with no manager', () => {
    const nodes = makeFixture(2000, 1);
    const t = buildTree(nodes);
    const depths = [...t.depth.values()];
    expect(Math.max(...depths)).toBeGreaterThanOrEqual(6);
    expect(Math.max(...depths)).toBeLessThanOrEqual(9);
    const fanouts = [...t.children.values()].map((c) => c.length);
    expect(Math.max(...fanouts)).toBeGreaterThanOrEqual(25);
    expect(t.children.get(t.roots[0]).length).toBeLessThanOrEqual(8);
    expect(t.orphans.length).toBeGreaterThanOrEqual(1);
    expect(t.orphans.length).toBeLessThanOrEqual(5);
    expect(t.roots.length - t.orphans.length).toBe(2);
    expect(nodes.some((n) => n.is_head && n.head_of)).toBe(true);
    expect(nodes.some((n) => n.head_acting)).toBe(true);
    expect(nodes.some((n) => n.temp_assignment?.kind === 'acting')).toBe(true);
    expect(nodes.some((n) => n.functional_title)).toBe(true);
    expect(new Set(nodes.map((n) => n.unit_name)).size).toBeGreaterThanOrEqual(8);
    expect(new Set(nodes.map((n) => n.branch_name)).size).toBeGreaterThanOrEqual(5);
    // Mostly Nepali names, some English ones.
    const english = nodes.filter((n) =>
      /^(Alice|Daniel|Emma|George|Hannah|James|Laura|Michael|Olivia|Peter|Sophie|Thomas) /.test(n.name_en),
    );
    expect(english.length).toBeGreaterThan(100);
    expect(english.length).toBeLessThan(600);
  });

  it('respects maxDepth', () => {
    const t = buildTree(makeFixture(1500, 2, { maxDepth: 4 }));
    expect(Math.max(...t.depth.values())).toBeLessThanOrEqual(4);
  });
});

describe('makeOpenRoles', () => {
  it('anchors most roles to managers and leaves a few unanchored', () => {
    const nodes = makeFixture(300, 5);
    const roles = makeOpenRoles(nodes, 40, 5);
    expect(roles).toHaveLength(40);
    expect(makeOpenRoles(nodes, 40, 5)).toEqual(roles);
    const managers = new Set(nodes.map((n) => n.manager_id));
    const anchored = roles.filter((r) => r.anchor_id);
    expect(anchored.length).toBeGreaterThan(20);
    expect(anchored.length).toBeLessThan(40);
    for (const r of anchored) expect(managers.has(r.anchor_id)).toBe(true);
    for (const r of roles) {
      expect(r).toMatchObject({ id: expect.stringMatching(/^req-/), title: expect.any(String), unit_name: expect.any(String) });
      expect(r.open).toBeGreaterThanOrEqual(1);
    }
  });
});
