/**
 * Keyboard moves around the org chart (a tree widget): what a key does given the card in focus. Pure: it returns what
 * should happen ({ current, toggle, open, clear, zoom }) and the caller does it. An empty object means "nothing".
 *
 * - ArrowDown: into the first report drawn (a collapsed manager is opened and the first report taken); inside a stacked
 *   column or a group grid, the card below.
 * - ArrowUp: the manager; inside a stacked column or a group grid, the card above (from a column's top card, the manager).
 * - ArrowLeft / ArrowRight: the previous / next report of the same manager (or the previous / next top-level card),
 *   with no wrapping; in a two-column stack they cross between the columns, and from the right column to the first
 *   report beside the stack.
 * - Home: the first root. Space: open or close. Enter: open the card. Escape: clear. + or =, - and 0: zoom in, out, fit.
 */

import { childrenInOrder } from './layout';

const cache = new WeakMap();

/** Parent, siblings and top-level order of a layout, built once per layout. */
function indexOf(layout) {
  const hit = cache.get(layout);
  if (hit) return hit;
  const parentOf = new Map();
  const edgeOf = new Map();
  for (const e of layout.edges ?? []) {
    edgeOf.set(e.parent, e);
    for (const c of e.children) parentOf.set(c, e.parent);
  }
  const groupOf = new Map();
  const groups = layout.groups ?? [];
  const inside = (b, g) => b.x >= g.x && b.y >= g.y && b.x + b.w <= g.x + g.w && b.y + b.h <= g.y + g.h;
  const forest = [];
  const grouped = groups.map(() => []);
  for (const [key, b] of layout.boxes) {
    if (parentOf.has(key)) continue;
    const gi = groups.findIndex((g) => inside(b, g));
    if (gi >= 0) {
      grouped[gi].push(key);
      groupOf.set(key, gi);
    } else forest.push(key);
  }
  const at = (k) => layout.boxes.get(k);
  forest.sort((a, b) => at(a).x - at(b).x || at(a).y - at(b).y);
  for (const g of grouped) g.sort((a, b) => at(a).y - at(b).y || at(a).x - at(b).x);
  const top = [...forest, ...grouped.flat()];
  const idx = { parentOf, edgeOf, groupOf, grouped, top };
  cache.set(layout, idx);
  return idx;
}

/** In a group grid, the card straight above (dir -1) or below (dir 1). */
function gridMove(idx, layout, key, dir) {
  const b = layout.boxes.get(key);
  const mates = idx.grouped[idx.groupOf.get(key)];
  let best = null;
  for (const k of mates) {
    const o = layout.boxes.get(k);
    if (o.x !== b.x || Math.sign(o.y - b.y) !== dir) continue;
    if (!best || Math.abs(o.y - b.y) < Math.abs(layout.boxes.get(best).y - b.y)) best = k;
  }
  return best;
}

/** The cards of a stacked column under `parent`, as [col][row] = key. */
function columnsOf(idx, layout, parent) {
  const cols = [];
  for (const k of idx.edgeOf.get(parent)?.children ?? []) {
    const b = layout.boxes.get(k);
    if (!b?.stacked) continue;
    (cols[b.col ?? 0] ??= [])[b.row ?? 0] = k;
  }
  return cols;
}

function sideways(idx, layout, key, dir) {
  const b = layout.boxes.get(key);
  const parent = idx.parentOf.get(key);
  if (parent == null) {
    const i = idx.top.indexOf(key);
    return idx.top[i + dir] ?? null;
  }
  const sibs = idx.edgeOf.get(parent).children;
  if (b.stacked) {
    const cols = columnsOf(idx, layout, parent);
    const col = b.col ?? 0;
    const next = cols[col + dir];
    if (next) return next[Math.min(b.row ?? 0, next.length - 1)];
    if (dir < 0) return null;
    return sibs.find((k) => !layout.boxes.get(k)?.stacked) ?? null;
  }
  const i = sibs.indexOf(key);
  const k = sibs[i + dir];
  if (k == null) return null;
  if (layout.boxes.get(k)?.stacked) {
    // Into a stack from its right: the top card of its last column.
    const cols = columnsOf(idx, layout, parent);
    return cols[cols.length - 1][0];
  }
  return k;
}

/**
 * @param {{ tree: object, expanded: Set<string>, layout: object, current: string|null, key: string }} args
 * @returns {{ current?: string, toggle?: string, open?: string, clear?: true, zoom?: 'in'|'out'|'fit' }}
 */
export function navigate({ tree, expanded, layout, current, key }) {
  switch (key) {
    case 'Escape':
    case 'Esc':
      return { clear: true };
    case '+':
    case '=':
      return { zoom: 'in' };
    case '-':
    case '_':
      return { zoom: 'out' };
    case '0':
      return { zoom: 'fit' };
    case 'Enter':
      return current != null ? { open: current } : {};
    case ' ':
    case 'Spacebar':
      return current != null && tree.children.has(current) ? { toggle: current } : {};
    default:
  }
  const moves = ['ArrowDown', 'ArrowUp', 'ArrowLeft', 'ArrowRight', 'Home'];
  if (!moves.includes(key) || !layout?.boxes) return {};
  const idx = indexOf(layout);
  const first = idx.top[0];
  const go = (k) => (k != null && k !== current ? { current: k } : {});
  if (key === 'Home') return go(first);

  if (current == null || !layout.boxes.has(current)) {
    // Nothing in focus, or the card in focus was folded away: its nearest drawn manager, else the first root.
    let p = current != null ? tree.parent.get(current) : null;
    while (p != null && !layout.boxes.has(p)) p = tree.parent.get(p);
    return go(p ?? first);
  }

  const b = layout.boxes.get(current);
  const parent = idx.parentOf.get(current);
  const inGrid = idx.groupOf.has(current);

  if (key === 'ArrowLeft') return go(sideways(idx, layout, current, -1));
  if (key === 'ArrowRight') return go(sideways(idx, layout, current, 1));

  if (key === 'ArrowUp') {
    if (b.stacked && (b.row ?? 0) > 0) return go(columnsOf(idx, layout, parent)[b.col ?? 0][b.row - 1]);
    if (inGrid) return go(gridMove(idx, layout, current, -1));
    return go(parent);
  }

  // ArrowDown
  if (b.stacked) return go(columnsOf(idx, layout, parent)[b.col ?? 0][(b.row ?? 0) + 1]);
  if (inGrid) return go(gridMove(idx, layout, current, 1));
  const edge = idx.edgeOf.get(current);
  if (edge?.children.length) return go(edge.children[0]);
  if (tree.children.has(current) && !expanded?.has(current)) {
    const opened = new Set(expanded ?? []);
    opened.add(current);
    const next = childrenInOrder(tree, opened, current, layout.opts);
    return next.length ? { toggle: current, current: next[0] } : { toggle: current };
  }
  return {};
}
