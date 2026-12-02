import { describe, expect, it } from 'vitest';
import { makeFixture, mulberry32 } from './fixture';
import { ancestors, buildTree, expandToLevel, focusSet, fold, hiddenCount, searchNodes, visibleIds, withPathTo } from './tree';

const p = (id, manager_id = null, extra = {}) => ({ id, name_en: id.toUpperCase(), manager_id, ...extra });

describe('buildTree', () => {
  it('links people to their managers and counts everyone below', () => {
    const t = buildTree([p('ram'), p('sita', 'ram'), p('hari', 'sita'), p('gita', 'ram')]);
    expect(t.roots).toEqual(['ram']);
    expect(t.children.get('ram')).toEqual(['sita', 'gita']); // bigger team first
    expect(t.parent.get('hari')).toBe('sita');
    expect(t.parent.get('ram')).toBeNull();
    expect(t.size.get('ram')).toBe(3);
    expect(t.size.get('sita')).toBe(1);
    expect(t.size.get('hari')).toBe(0);
    expect(t.depth.get('hari')).toBe(2);
    expect(t.children.has('hari')).toBe(false);
    expect(t.byId.get('sita').name_en).toBe('SITA');
  });

  it('prefers parent_id (the nearest visible manager) over manager_id', () => {
    const t = buildTree([p('a'), p('b'), { id: 'c', name_en: 'C', manager_id: null, parent_id: 'a' }, { ...p('d', 'b'), parent_id: 'a' }]);
    expect(t.parent.get('c')).toBe('a');
    expect(t.parent.get('d')).toBe('a');
    // A null parent_id falls back to manager_id.
    expect(buildTree([p('a'), { ...p('b', 'a'), parent_id: null }]).parent.get('b')).toBe('a');
  });

  it('sorts roots like the browser: biggest team, then name ignoring case and accents', () => {
    const t = buildTree([
      { id: 'b', name_en: 'ćaro', manager_id: null },
      { id: 'a', name_en: 'Zed', manager_id: null },
      { id: 'c', name_en: 'bina', manager_id: null },
    ]);
    expect(t.roots.map((id) => t.byId.get(id).name_en)).toEqual(['bina', 'ćaro', 'Zed']);
    const t2 = buildTree([p('x'), p('y'), p('y1', 'y')]);
    expect(t2.roots).toEqual(['y', 'x']);
  });

  it('breaks loops: the first person met on a cycle becomes a root', () => {
    const t = buildTree([p('a', 'b'), p('b', 'a')]);
    expect(t.roots).toEqual(['a']);
    expect(t.parent.get('b')).toBe('a');
    expect(t.size.get('a')).toBe(1);
    // A longer cycle, and someone hanging off it.
    const t3 = buildTree([p('x', 'z'), p('y', 'x'), p('z', 'y'), p('w', 'y')]);
    expect(t3.roots).toEqual(['x']);
    expect(t3.size.get('x')).toBe(3);
    expect([...t3.depth.keys()].sort()).toEqual(['w', 'x', 'y', 'z']);
  });

  it('breaks loops exactly as the original walk does, on random graphs full of cycles', () => {
    // The walk from OrgChartPage, unchanged: the reference.
    const reference = (nodes) => {
      const byId = new Map(nodes.map((n) => [n.id, n]));
      const parent = new Map();
      for (const n of nodes) if (n.manager_id && byId.has(n.manager_id) && n.manager_id !== n.id) parent.set(n.id, n.manager_id);
      for (const n of nodes) {
        const seen = new Set([n.id]);
        let cur = parent.get(n.id);
        while (cur) {
          if (seen.has(cur)) {
            parent.delete(n.id);
            break;
          }
          seen.add(cur);
          cur = parent.get(cur);
        }
      }
      return parent;
    };
    const rand = mulberry32(5);
    for (let round = 0; round < 100; round++) {
      const n = 1 + Math.floor(rand() * 60);
      const nodes = Array.from({ length: n }, (_, i) => p(`n${i}`, rand() < 0.1 ? null : `n${Math.floor(rand() * (n + 2))}`));
      const want = reference(nodes);
      const t = buildTree(nodes);
      for (const node of nodes) expect(t.parent.get(node.id)).toBe(want.get(node.id) ?? null);
      expect(t.depth.size).toBe(n);
    }
  });

  it('treats a self-manager, a missing manager and a hidden manager as no manager', () => {
    const t = buildTree([p('a', 'a'), p('b', 'ghost'), p('c', null), p('d', 'c')]);
    expect(t.roots).toEqual(['c', 'a', 'b']);
    expect(t.orphans).toEqual(['a', 'b']);
  });

  it('copes with nothing, nulls and missing names', () => {
    expect(buildTree([]).roots).toEqual([]);
    expect(buildTree(null).roots).toEqual([]);
    const t = buildTree([{ id: 'x' }, { id: 'y', name_en: null, manager_id: 'x' }, null]);
    expect(t.roots).toEqual(['x']);
    expect(t.children.get('x')).toEqual(['y']);
  });

  it('handles a very long chain without recursion', () => {
    const nodes = Array.from({ length: 20000 }, (_, i) => p(`n${i}`, i ? `n${i - 1}` : null));
    const t = buildTree(nodes);
    expect(t.size.get('n0')).toBe(19999);
    expect(t.depth.get('n19999')).toBe(19999);
    expect(ancestors(t, 'n5')).toEqual(['n0', 'n1', 'n2', 'n3', 'n4']);
  });
});

describe('opening and closing', () => {
  const t = buildTree([p('r'), p('a', 'r'), p('b', 'r'), p('a1', 'a'), p('a2', 'a'), p('a11', 'a1'), p('o')]);

  it('ancestors: root first, without the person', () => {
    expect(ancestors(t, 'a11')).toEqual(['r', 'a', 'a1']);
    expect(ancestors(t, 'r')).toEqual([]);
    expect(ancestors(t, 'nobody')).toEqual([]);
  });

  it('expandToLevel opens managers above the level', () => {
    expect(expandToLevel(t, 0)).toEqual(new Set());
    expect(expandToLevel(t, 1)).toEqual(new Set(['r']));
    expect(expandToLevel(t, 2)).toEqual(new Set(['r', 'a']));
    expect(expandToLevel(t, Infinity)).toEqual(new Set(['r', 'a', 'a1']));
  });

  it('focusSet opens the chain to a person and their own reports only', () => {
    expect(focusSet(t, 'a1')).toEqual(new Set(['r', 'a', 'a1']));
    expect(focusSet(t, 'b')).toEqual(new Set(['r']));
    expect(focusSet(t, 'nobody')).toEqual(new Set());
  });

  it('withPathTo adds the chain without changing the original set', () => {
    const base = new Set(['b']);
    const out = withPathTo(t, base, 'a11');
    expect(out).toEqual(new Set(['b', 'r', 'a', 'a1']));
    expect(base).toEqual(new Set(['b']));
  });

  it('visibleIds lists the drawn people in pre-order', () => {
    expect(visibleIds(t, new Set())).toEqual(['r', 'o']);
    expect(visibleIds(t, new Set(['r']))).toEqual(['r', 'a', 'b', 'o']);
    expect(visibleIds(t, expandToLevel(t, Infinity))).toEqual(['r', 'a', 'a1', 'a11', 'a2', 'b', 'o']);
    // A closed manager hides everyone below, even people whose own manager is open.
    expect(visibleIds(t, new Set(['a', 'a1']))).toEqual(['r', 'o']);
  });

  it('hiddenCount counts what a closed manager, or one below, hides', () => {
    expect(hiddenCount(t, new Set(), 'r')).toBe(5);
    expect(hiddenCount(t, new Set(['r']), 'r')).toBe(3);
    expect(hiddenCount(t, new Set(['r', 'a']), 'r')).toBe(1);
    expect(hiddenCount(t, expandToLevel(t, Infinity), 'r')).toBe(0);
    expect(hiddenCount(t, new Set(), 'b')).toBe(0);
  });

  it('agrees with visibleIds on a large company', () => {
    const big = buildTree(makeFixture(1500, 9));
    const open = new Set([...big.children.keys()].filter((_, i) => i % 3));
    const drawn = visibleIds(big, open).length;
    const hidden = big.roots.reduce((s, r) => s + hiddenCount(big, open, r), 0);
    expect(drawn + hidden).toBe(big.byId.size);
  });
});

describe('searchNodes', () => {
  const t = buildTree([
    p('1', null, { name_en: 'Anita Shrestha', designation: 'Managing Director' }),
    p('2', '1', { name_en: 'Bishnu Anand', designation: 'Accountant', unit_name: 'Finance' }),
    p('3', '1', { name_en: 'Ánand Karki', designation: 'Driver' }),
    p('4', '1', { name_en: 'Ram Thapa', functional_title: 'Anand Desk Lead' }),
    p('5', '1', { name_en: 'Sita Joshi', designation: 'Officer', unit_name: 'Planning and Analysis' }),
    p('6', '1', { name_en: 'Ramesh Thapa Magar', designation: 'Officer' }),
  ]);

  it('ranks a name prefix, then a word prefix, then title or unit matches', () => {
    expect(searchNodes(t, 'anand')).toEqual(['3', '2', '4']);
    expect(searchNodes(t, 'an')).toEqual(['3', '1', '2', '4', '5']);
  });

  it('ignores case and accents, and matches several words', () => {
    expect(searchNodes(t, 'ANAND KAR')).toEqual(['3']);
    expect(searchNodes(t, 'thapa ram')).toEqual(['4', '6']);
    expect(searchNodes(t, '  finance ')).toEqual(['2']);
    expect(fold('Ćaro  ')).toBe('caro');
  });

  it('returns nothing for an empty query and respects the limit', () => {
    expect(searchNodes(t, '')).toEqual([]);
    expect(searchNodes(t, '   ')).toEqual([]);
    expect(searchNodes(t, 'a', 2)).toHaveLength(2);
    expect(searchNodes(t, 'zzz')).toEqual([]);
  });
});
