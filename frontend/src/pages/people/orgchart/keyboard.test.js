import { describe, expect, it } from 'vitest';
import { navigate } from './keyboard';
import { layoutForest } from './layout';
import { buildTree } from './tree';

const person = (id, manager_id = null) => ({ id, name_en: id, manager_id });

function setup(nodes, expanded, openRoles) {
  const tree = buildTree(nodes);
  const layout = layoutForest(tree, expanded, { openRoles });
  const nav = (current, key) => navigate({ tree, expanded, layout, current, key });
  return { tree, layout, nav };
}

// r ── m ── l1..l5 (a stacked column), s ── s1
//   ├─ x ── x1, x2 (collapsed)
//   └─ y
// o1, o2, o3 have no manager (the "No manager set" grid, two columns); one open role with no anchor.
const NODES = [person('r'), person('m', 'r'), person('s', 'm'), person('s1', 's'), person('x', 'r'), person('x1', 'x'), person('x2', 'x')];
for (let i = 1; i <= 5; i++) NODES.push(person(`l${i}`, 'm'));
NODES.push(person('y', 'r'), person('o1'), person('o2'), person('o3'));
const { tree, layout, nav } = setup(NODES, new Set(['r', 'm', 's']), [{ id: 'q', anchor_id: null }]);

describe('navigate: keys that do not move', () => {
  it('clears, zooms, opens and toggles', () => {
    expect(nav('m', 'Escape')).toEqual({ clear: true });
    expect(nav(null, 'Escape')).toEqual({ clear: true });
    expect(nav('m', '+')).toEqual({ zoom: 'in' });
    expect(nav('m', '=')).toEqual({ zoom: 'in' });
    expect(nav('m', '-')).toEqual({ zoom: 'out' });
    expect(nav('m', '0')).toEqual({ zoom: 'fit' });
    expect(nav('m', 'Enter')).toEqual({ open: 'm' });
    expect(nav(null, 'Enter')).toEqual({});
    expect(nav('m', ' ')).toEqual({ toggle: 'm' });
    expect(nav('x', ' ')).toEqual({ toggle: 'x' });
    expect(nav('y', ' ')).toEqual({});
    expect(nav(null, ' ')).toEqual({});
    expect(nav('m', 'a')).toEqual({});
    expect(nav('m', 'Tab')).toEqual({});
  });
});

describe('navigate: moving through the tree', () => {
  it('starts at the first root when nothing has focus', () => {
    expect(nav(null, 'ArrowDown')).toEqual({ current: 'r' });
    expect(nav(undefined, 'ArrowRight')).toEqual({ current: 'r' });
    expect(nav('m', 'Home')).toEqual({ current: 'r' });
    expect(nav('r', 'Home')).toEqual({});
  });

  it('goes down to the first report drawn, which is the top of a stack', () => {
    expect(nav('r', 'ArrowDown')).toEqual({ current: 'm' });
    expect(nav('m', 'ArrowDown')).toEqual({ current: 'l1' });
    expect(nav('s', 'ArrowDown')).toEqual({ current: 's1' });
  });

  it('opens a collapsed manager on the way down', () => {
    expect(nav('x', 'ArrowDown')).toEqual({ toggle: 'x', current: 'x1' });
  });

  it('does nothing going down from a leaf, or up from a root', () => {
    expect(nav('y', 'ArrowDown')).toEqual({});
    expect(nav('s1', 'ArrowDown')).toEqual({});
    expect(nav('r', 'ArrowUp')).toEqual({});
  });

  it('goes up to the manager', () => {
    expect(nav('s1', 'ArrowUp')).toEqual({ current: 's' });
    expect(nav('m', 'ArrowUp')).toEqual({ current: 'r' });
  });

  it('moves between siblings without wrapping', () => {
    expect(nav('m', 'ArrowRight')).toEqual({ current: 'x' });
    expect(nav('x', 'ArrowRight')).toEqual({ current: 'y' });
    expect(nav('y', 'ArrowRight')).toEqual({});
    expect(nav('x', 'ArrowLeft')).toEqual({ current: 'm' });
    expect(nav('m', 'ArrowLeft')).toEqual({});
    expect(nav('s1', 'ArrowLeft')).toEqual({});
  });

  it('moves up and down inside a stacked column, and up out of its top', () => {
    expect(nav('l1', 'ArrowDown')).toEqual({ current: 'l2' });
    expect(nav('l3', 'ArrowUp')).toEqual({ current: 'l2' });
    expect(nav('l5', 'ArrowDown')).toEqual({});
    expect(nav('l1', 'ArrowUp')).toEqual({ current: 'm' });
  });

  it('steps sideways out of a column to the report beside it, and back to its top', () => {
    expect(nav('l3', 'ArrowRight')).toEqual({ current: 's' });
    expect(nav('l3', 'ArrowLeft')).toEqual({});
    expect(nav('s', 'ArrowLeft')).toEqual({ current: 'l1' });
    expect(nav('s', 'ArrowRight')).toEqual({});
  });

  it('moves across the top level: trees, then the grid of people with no manager, then open roles', () => {
    const box = (k) => layout.boxes.get(k);
    expect(box('o1').y).toBe(box('o2').y);
    expect(box('o3').x).toBe(box('o1').x);
    expect(nav('r', 'ArrowRight')).toEqual({ current: 'o1' });
    expect(nav('o1', 'ArrowRight')).toEqual({ current: 'o2' });
    expect(nav('o3', 'ArrowRight')).toEqual({ current: 'role:q' });
    expect(nav('role:q', 'ArrowRight')).toEqual({});
    expect(nav('o1', 'ArrowLeft')).toEqual({ current: 'r' });
    expect(nav('o1', 'ArrowDown')).toEqual({ current: 'o3' });
    expect(nav('o3', 'ArrowUp')).toEqual({ current: 'o1' });
    expect(nav('o2', 'ArrowDown')).toEqual({});
    expect(nav('o1', 'ArrowUp')).toEqual({});
    expect(nav('role:q', 'Enter')).toEqual({ open: 'role:q' });
    expect(nav('role:q', ' ')).toEqual({});
  });

  it('recovers when the card in focus has been folded away', () => {
    const closed = setup(NODES, new Set(['r', 'm']));
    expect(closed.nav('s1', 'ArrowDown')).toEqual({ current: 's' });
    const shut = setup(NODES, new Set());
    expect(shut.nav('l3', 'ArrowLeft')).toEqual({ current: 'r' });
    expect(shut.nav('nobody', 'ArrowUp')).toEqual({ current: 'r' });
  });

  it('ignores moves without a layout', () => {
    expect(navigate({ tree, expanded: new Set(), layout: null, current: 'r', key: 'ArrowDown' })).toEqual({});
  });
});

describe('navigate: two-column stacks', () => {
  const nodes = [person('w'), person('sub', 'w'), person('sub1', 'sub')];
  for (let i = 0; i < 11; i++) nodes.push(person(`l${String(i).padStart(2, '0')}`, 'w'));
  const two = setup(nodes, new Set(['w', 'sub']));
  const box = (k) => two.layout.boxes.get(k);

  it('lays out six cards on the left and five on the right', () => {
    expect(box('l05')).toMatchObject({ col: 0, row: 5 });
    expect(box('l06')).toMatchObject({ col: 1, row: 0 });
    expect(box('l10')).toMatchObject({ col: 1, row: 4 });
  });

  it('crosses between the columns on the same row', () => {
    expect(two.nav('l02', 'ArrowRight')).toEqual({ current: 'l08' });
    expect(two.nav('l08', 'ArrowLeft')).toEqual({ current: 'l02' });
    expect(two.nav('l05', 'ArrowRight')).toEqual({ current: 'l10' }); // the shorter column's last card
    expect(two.nav('l02', 'ArrowLeft')).toEqual({});
  });

  it('leaves the right column for the report beside the stack, and comes back to its top', () => {
    expect(two.nav('l08', 'ArrowRight')).toEqual({ current: 'sub' });
    expect(two.nav('sub', 'ArrowLeft')).toEqual({ current: 'l06' });
  });

  it('moves within each column', () => {
    expect(two.nav('l06', 'ArrowDown')).toEqual({ current: 'l07' });
    expect(two.nav('l10', 'ArrowDown')).toEqual({});
    expect(two.nav('l06', 'ArrowUp')).toEqual({ current: 'w' });
    expect(two.nav('w', 'ArrowDown')).toEqual({ current: 'l00' });
  });

  it('opens a collapsed manager whose first report will be the top of a stack', () => {
    const shut = setup(nodes, new Set());
    expect(shut.nav('w', 'ArrowDown')).toEqual({ toggle: 'w', current: 'l00' });
  });
});
