/**
 * Connector lines for a layout from layoutForest: one SVG path per parent, orthogonal, with rounded corners.
 *
 * - A trunk runs from the parent's bottom-centre down to the middle of the gap above its reports, where a bus runs
 *   across to the outermost reports; each report gets a drop to its top-centre. The trunk turns into the bus, and the
 *   bus into the outermost drops, with quarter curves of radius r = min(radius, |dx| / 2, gap / 4); reports between
 *   meet the bus at a plain T, and a report straight below the parent gets a straight line.
 * - A stacked column hangs off the bus like a report would, at its spine: the spine runs down the left of a single
 *   column (or between two columns) and a rounded tick leaves it for each card's left-middle (right-middle for cards
 *   left of the spine). The spine ends in the tick of the lowest card.
 *
 * Paths use absolute M, V, H and Q commands only, with coordinates rounded to 0.01.
 */

/** A coordinate for a path: finite, at most two decimals, never "-0". */
export function fmt(n) {
  if (!Number.isFinite(n)) return '0';
  const v = Math.round(n * 100) / 100;
  return Object.is(v, -0) || v === 0 ? '0' : String(v);
}

const M = (x, y) => `M${fmt(x)} ${fmt(y)}`;
const V = (y) => `V${fmt(y)}`;
const H = (x) => `H${fmt(x)}`;
const Q = (cx, cy, x, y) => `Q${fmt(cx)} ${fmt(cy)} ${fmt(x)} ${fmt(y)}`;

/** The rest of a stacked column's path, from the pen on the spine at x = sx, above the first card. */
function spineTail(sx, cards, radius) {
  const ticks = cards.map((b) => {
    const dir = b.x + b.w / 2 >= sx ? 1 : -1;
    return { cy: b.y + b.h / 2, dir, end: dir > 0 ? b.x : b.x + b.w };
  });
  const shortest = Math.min(...ticks.map((t) => Math.abs(t.end - sx)));
  const rt = Math.max(0, Math.min(radius, shortest / 2));
  const last = Math.max(...ticks.map((t) => t.cy));
  const tick = (t) => `${Q(sx, t.cy, sx + t.dir * rt, t.cy)}${H(t.end)}`;
  let d = V(last - rt);
  let ended = false;
  for (const t of ticks) {
    if (t.cy !== last) continue;
    d += ended ? `${M(sx, last - rt)}${tick(t)}` : tick(t);
    ended = true;
  }
  for (const t of ticks) if (t.cy !== last) d += `${M(sx, t.cy - rt)}${tick(t)}`;
  return d;
}

/**
 * @param {{ boxes: Map, edges: Array<{ parent, children, stacked, spineX? }> }} layout
 * @param {{ radius?: number }} [opts]
 * @returns {Array<{ parent: string, d: string, children: string[] }>}
 */
export function connectorPaths(layout, opts = {}) {
  const radius = Math.max(0, opts.radius ?? 10);
  const out = [];
  for (const e of layout?.edges ?? []) {
    const P = layout.boxes.get(e.parent);
    const kids = e.children.map((k) => layout.boxes.get(k)).filter(Boolean);
    if (!P || !kids.length) continue;
    const px = P.x + P.w / 2;
    const py = P.y + P.h;
    const top = Math.min(...kids.map((b) => b.y));
    const gap = Math.max(0, top - py);
    const midY = py + gap / 2;
    const rmax = Math.min(radius, gap / 4);

    const drops = [];
    const column = kids.filter((b) => b.stacked);
    for (const b of kids) if (!b.stacked) drops.push({ x: b.x + b.w / 2, tail: () => V(b.y) });
    if (column.length) {
      const two = column.some((b) => b.col === 1);
      const left = Math.min(...column.map((b) => b.x));
      const sx = e.spineX ?? (two ? (Math.max(...column.filter((b) => !b.col).map((b) => b.x + b.w)) + left) / 2 : left - 20);
      drops.push({ x: sx, tail: () => spineTail(sx, column, radius) });
    }
    drops.sort((a, b) => a.x - b.x);

    const eps = 0.5;
    const L = drops.filter((d) => d.x < px - eps);
    const R = drops.filter((d) => d.x > px + eps);
    const C = drops.filter((d) => Math.abs(d.x - px) <= eps);
    const parts = [];
    if (!L.length && !R.length) {
      parts.push(`${M(px, py)}${V(midY)}${C[0].tail()}`);
    } else {
      // Fillet radius where the trunk turns into the bus on each side (bounded by the nearest drop on that side).
      const rl = L.length ? Math.min(rmax, (px - L[L.length - 1].x) / 2) : 0;
      const rr = R.length ? Math.min(rmax, (R[0].x - px) / 2) : 0;
      const branch = (ext, dir, rs) => {
        const rE = Math.min(rmax, Math.abs(ext.x - px) / 2);
        return `${Q(px, midY, px + dir * rs, midY)}${H(ext.x - dir * rE)}${Q(ext.x, midY, ext.x, midY + rE)}${ext.tail()}`;
      };
      const oneSide = !C.length && (!L.length || !R.length);
      if (oneSide) {
        const [ext, dir, rs] = L.length ? [L[0], -1, rl] : [R[R.length - 1], 1, rr];
        parts.push(`${M(px, py)}${V(midY - rs)}${branch(ext, dir, rs)}`);
      } else {
        const trunk = C.length ? `${V(midY)}${C[0].tail()}` : V(midY - Math.min(L.length ? rl : rr, R.length ? rr : rl));
        parts.push(`${M(px, py)}${trunk}`);
        if (L.length) parts.push(`${M(px, midY - rl)}${branch(L[0], -1, rl)}`);
        if (R.length) parts.push(`${M(px, midY - rr)}${branch(R[R.length - 1], 1, rr)}`);
      }
    }
    // Reports between the outermost ones meet the bus at a T.
    for (const d of [...L.slice(1), ...C.slice(1), ...R.slice(0, -1)]) parts.push(`${M(d.x, midY)}${d.tail()}`);
    out.push({ parent: e.parent, d: parts.join(''), children: e.children });
  }
  return out;
}
