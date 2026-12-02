/**
 * The org chart's camera: pure maths on cam = { x, y, k }, where a world point p shows on screen at p·k + (x, y).
 * Zoom, pan, fit and clamp, the easing curve the app's motion uses (--hj-ease), interpolation between two cameras,
 * the level of detail for a zoom, and a grid index for finding the cards in view.
 */

export const LIMITS = Object.freeze({ min: 0.15, max: 2 });

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

/** Zoom by `factor`, keeping the world point under the screen point `point` where it is. */
export function zoomAt(cam, point, factor, limits = LIMITS) {
  const k = clamp(cam.k * (Number.isFinite(factor) && factor > 0 ? factor : 1), limits.min, limits.max);
  const wx = (point.x - cam.x) / cam.k;
  const wy = (point.y - cam.y) / cam.k;
  return { x: point.x - wx * k, y: point.y - wy * k, k };
}

export function panBy(cam, dx, dy) {
  return { x: cam.x + dx, y: cam.y + dy, k: cam.k };
}

/**
 * The camera that shows `bounds` whole and centred in `viewport`, `pad` px from the edges, never closer than `maxK`.
 * The zoom stays within `limits` (an optional fifth argument), so a chart too big to fit at the smallest zoom is centred.
 */
export function fit(bounds, viewport, pad = 48, maxK = 1, limits = LIMITS) {
  const bw = Math.max(0, bounds?.w ?? 0);
  const bh = Math.max(0, bounds?.h ?? 0);
  let k = maxK;
  if (bw > 0) k = Math.min(k, (viewport.w - 2 * pad) / bw);
  if (bh > 0) k = Math.min(k, (viewport.h - 2 * pad) / bh);
  k = clamp(k, limits.min, Math.max(limits.min, Math.min(limits.max, maxK)));
  return {
    x: viewport.w / 2 - ((bounds?.x ?? 0) + bw / 2) * k,
    y: viewport.h / 2 - ((bounds?.y ?? 0) + bh / 2) * k,
    k,
  };
}

/** Keep at least `margin` px of the content on screen on each axis (all of it, when it is smaller than that). */
export function clampCam(cam, bounds, viewport, margin = 80) {
  const axis = (pos, b0, size, view) => {
    const shown = Math.max(0, size) * cam.k;
    const m = Math.max(0, Math.min(margin, shown, view));
    const lo = m - (b0 + Math.max(0, size)) * cam.k;
    const hi = view - m - b0 * cam.k;
    return clamp(pos, lo, hi);
  };
  return {
    x: axis(cam.x, bounds.x, bounds.w, viewport.w),
    y: axis(cam.y, bounds.y, bounds.h, viewport.h),
    k: cam.k,
  };
}

/** The camera with `box` centred in the viewport at zoom `k` (the current zoom by default). */
export function centerOn(cam, box, viewport, k = cam.k) {
  const kk = clamp(k, LIMITS.min, LIMITS.max);
  return {
    x: viewport.w / 2 - (box.x + (box.w ?? 0) / 2) * kk,
    y: viewport.h / 2 - (box.y + (box.h ?? 0) / 2) * kk,
    k: kk,
  };
}

// cubic-bezier(0.32, 0.72, 0, 1): x(s) and y(s) of the curve from (0,0) to (1,1), and dx/ds.
const X1 = 0.32;
const Y1 = 0.72;
const X2 = 0;
const Y2 = 1;
const bez = (s, a, b) => 3 * (1 - s) * (1 - s) * s * a + 3 * (1 - s) * s * s * b + s * s * s;
const dBez = (s, a, b) => 3 * (1 - s) * (1 - s) * a + 6 * (1 - s) * s * (b - a) + 3 * s * s * (1 - b);

/** The curve parameter s with x(s) = t: Newton's method, falling back to bisection (x is monotonic). */
function solveS(t) {
  let s = t;
  for (let i = 0; i < 8; i++) {
    const err = bez(s, X1, X2) - t;
    if (Math.abs(err) < 1e-7) return s;
    const d = dBez(s, X1, X2);
    if (Math.abs(d) < 1e-6) break;
    s -= err / d;
    if (s < 0 || s > 1) break;
  }
  let lo = 0;
  let hi = 1;
  s = t;
  for (let i = 0; i < 60; i++) {
    const x = bez(s, X1, X2);
    if (Math.abs(x - t) < 1e-9) break;
    if (x < t) lo = s;
    else hi = s;
    s = (lo + hi) / 2;
  }
  return s;
}

/** The app's easing curve, cubic-bezier(0.32, 0.72, 0, 1): 0 at 0, 1 at 1, rising throughout. */
export function ease(t) {
  if (!(t > 0)) return 0;
  if (t >= 1) return 1;
  return bez(solveS(t), Y1, Y2);
}

/**
 * Between cameras `a` (t = 0) and `b` (t = 1): the zoom moves evenly in log space and the world point at the centre of
 * the view moves in a straight line. Pass `viewport` (an optional fourth argument) to use the viewport's centre; without
 * it the screen's top-left corner is used.
 */
export function lerpCam(a, b, t, viewport) {
  if (!(t > 0)) return { x: a.x, y: a.y, k: a.k };
  if (t >= 1) return { x: b.x, y: b.y, k: b.k };
  const k = Math.exp(Math.log(a.k) + (Math.log(b.k) - Math.log(a.k)) * t);
  const cx = viewport ? viewport.w / 2 : 0;
  const cy = viewport ? viewport.h / 2 : 0;
  const ax = (cx - a.x) / a.k;
  const ay = (cy - a.y) / a.k;
  const wx = ax + ((cx - b.x) / b.k - ax) * t;
  const wy = ay + ((cy - b.y) / b.k - ay) * t;
  return { x: cx - wx * k, y: cy - wy * k, k };
}

export function screenToWorld(cam, p) {
  return { x: (p.x - cam.x) / cam.k, y: (p.y - cam.y) / cam.k };
}

export function worldToScreen(cam, p) {
  return { x: p.x * cam.k + cam.x, y: p.y * cam.k + cam.y };
}

/** Charts this small never turn into bare shapes: every name stays on screen, however far out. */
export const SMALL_CHART = 150;

/** The lowest zoom for a chart of `count` cards: a small chart stops where names can still be read. */
export function limitsFor(count) {
  return count <= SMALL_CHART ? { min: 0.25, max: LIMITS.max } : LIMITS;
}

/** How much a card shows at zoom k, for a chart of `count` cards. */
export function lodFor(k, count = Infinity) {
  if (k >= 0.55) return 'full';
  if (k >= 0.25 || count <= SMALL_CHART) return 'compact';
  return 'block';
}

/** The part of the world in view, widened by `margin` screen px on every side. */
export function viewRect(cam, viewport, margin = 0) {
  return {
    x: (-cam.x - margin) / cam.k,
    y: (-cam.y - margin) / cam.k,
    w: (viewport.w + 2 * margin) / cam.k,
    h: (viewport.h + 2 * margin) / cam.k,
  };
}

/** Whether box `b` and rect `r` overlap with a positive area (touching edges do not count). */
export function intersects(b, r) {
  return b.x < r.x + r.w && b.x + b.w > r.x && b.y < r.y + r.h && b.y + b.h > r.y;
}

/**
 * An index of `boxes` (a Map, or any iterable of [key, box]) in square buckets of `bucket` world px. The returned
 * function gives the keys of every box that intersects a rect, exactly as testing each box would.
 */
export function makeCuller(boxes, bucket = 512) {
  const size = bucket > 0 ? bucket : 512;
  const cells = new Map();
  const all = [];
  for (const [key, b] of boxes ?? []) {
    all.push([key, b]);
    const i0 = Math.floor(b.x / size);
    const i1 = Math.floor((b.x + b.w) / size);
    const j0 = Math.floor(b.y / size);
    const j1 = Math.floor((b.y + b.h) / size);
    for (let i = i0; i <= i1; i++) {
      for (let j = j0; j <= j1; j++) {
        const id = `${i},${j}`;
        if (cells.has(id)) cells.get(id).push([key, b]);
        else cells.set(id, [[key, b]]);
      }
    }
  }
  return (rect) => {
    const out = new Set();
    if (!rect) return out;
    const i0 = Math.floor(rect.x / size);
    const i1 = Math.floor((rect.x + rect.w) / size);
    const j0 = Math.floor(rect.y / size);
    const j1 = Math.floor((rect.y + rect.h) / size);
    const span = (i1 - i0 + 1) * (j1 - j0 + 1);
    if (!Number.isFinite(span) || span > cells.size) {
      for (const [key, b] of all) if (intersects(b, rect)) out.add(key);
      return out;
    }
    for (let i = i0; i <= i1; i++) {
      for (let j = j0; j <= j1; j++) {
        const cell = cells.get(`${i},${j}`);
        if (cell) for (const [key, b] of cell) if (!out.has(key) && intersects(b, rect)) out.add(key);
      }
    }
    return out;
  };
}
