import { describe, expect, it } from 'vitest';
import {
  centerOn,
  clampCam,
  ease,
  fit,
  intersects,
  lerpCam,
  LIMITS,
  limitsFor,
  lodFor,
  makeCuller,
  panBy,
  screenToWorld,
  SMALL_CHART,
  viewRect,
  worldToScreen,
  zoomAt,
} from './camera';
import { mulberry32 } from './fixture';

const close = (a, b, eps = 1e-9) => expect(Math.abs(a - b)).toBeLessThanOrEqual(eps);

describe('zoomAt', () => {
  it('keeps the world point under the cursor where it is', () => {
    const rand = mulberry32(3);
    for (let i = 0; i < 500; i++) {
      const cam = { x: rand() * 2000 - 1000, y: rand() * 2000 - 1000, k: 0.15 + rand() * 1.85 };
      const point = { x: rand() * 1600, y: rand() * 900 };
      const before = screenToWorld(cam, point);
      const next = zoomAt(cam, point, 0.5 + rand() * 1.5);
      const after = screenToWorld(next, point);
      close(after.x, before.x, 1e-6);
      close(after.y, before.y, 1e-6);
      expect(next.k).toBeGreaterThanOrEqual(LIMITS.min);
      expect(next.k).toBeLessThanOrEqual(LIMITS.max);
    }
  });

  it('clamps the zoom, still pinned at the cursor', () => {
    const cam = { x: 10, y: 20, k: 1.5 };
    const z = zoomAt(cam, { x: 300, y: 200 }, 10);
    expect(z.k).toBe(2);
    const w = screenToWorld(z, { x: 300, y: 200 });
    close(w.x, (300 - 10) / 1.5);
    expect(zoomAt(cam, { x: 0, y: 0 }, 0.001).k).toBe(0.15);
    expect(zoomAt(cam, { x: 0, y: 0 }, 3, { min: 0.5, max: 4 }).k).toBe(4);
    // A nonsense factor changes nothing.
    expect(zoomAt(cam, { x: 5, y: 5 }, NaN)).toEqual(cam);
  });
});

describe('pan, conversions and view rect', () => {
  it('pans by screen pixels', () => {
    expect(panBy({ x: 1, y: 2, k: 0.5 }, 10, -4)).toEqual({ x: 11, y: -2, k: 0.5 });
  });

  it('converts between screen and world both ways', () => {
    const cam = { x: 120, y: -40, k: 0.8 };
    const p = { x: 333, y: 77 };
    const back = screenToWorld(cam, worldToScreen(cam, p));
    close(back.x, p.x);
    close(back.y, p.y);
    expect(worldToScreen(cam, { x: 0, y: 0 })).toEqual({ x: 120, y: -40 });
  });

  it('gives the world rect in view, widened by a screen margin', () => {
    const cam = { x: -100, y: 50, k: 2 };
    expect(viewRect(cam, { w: 800, h: 600 })).toEqual({ x: 50, y: -25, w: 400, h: 300 });
    expect(viewRect(cam, { w: 800, h: 600 }, 100)).toEqual({ x: 0, y: -75, w: 500, h: 400 });
  });

  it('picks the level of detail at the thresholds', () => {
    expect(lodFor(2)).toBe('full');
    expect(lodFor(0.55)).toBe('full');
    expect(lodFor(0.549)).toBe('compact');
    expect(lodFor(0.25)).toBe('compact');
    expect(lodFor(0.249)).toBe('block');
    expect(lodFor(0.15)).toBe('block');
  });

  it('never blanks the names of a small chart', () => {
    expect(lodFor(0.15, SMALL_CHART)).toBe('compact');
    expect(lodFor(0.15, SMALL_CHART + 1)).toBe('block');
    expect(lodFor(0.6, 10)).toBe('full');
  });

  it('stops a small chart zooming out past where names read, and fits it no further out', () => {
    expect(limitsFor(31).min).toBe(0.25);
    expect(limitsFor(2000)).toEqual(LIMITS);
    // 31 people laid wide: a plain fit would go to about 0.1; the small-chart floor holds it at 0.25.
    const wide = { x: 0, y: 0, w: 12000, h: 600 };
    expect(fit(wide, { w: 1300, h: 700 }, 64, 1).k).toBeLessThan(0.25);
    expect(fit(wide, { w: 1300, h: 700 }, 64, 1, limitsFor(31)).k).toBe(0.25);
  });
});

describe('fit, clamp and centre', () => {
  const view = { w: 1200, h: 800 };

  it('fits the content centred with padding, never closer than maxK', () => {
    const b = { x: 100, y: 50, w: 4000, h: 1000 };
    const cam = fit(b, view);
    close(cam.k, (1200 - 96) / 4000);
    const tl = worldToScreen(cam, { x: b.x, y: b.y });
    const br = worldToScreen(cam, { x: b.x + b.w, y: b.y + b.h });
    close(tl.x, 48);
    close(br.x, 1152);
    close((tl.y + br.y) / 2, 400);
    expect(fit({ x: 0, y: 0, w: 100, h: 50 }, view).k).toBe(1);
    expect(fit({ x: 0, y: 0, w: 100, h: 50 }, view, 48, 1.5).k).toBe(1.5);
  });

  it('stays within the zoom limits for huge or empty content', () => {
    const huge = fit({ x: 0, y: 0, w: 200000, h: 3000 }, view);
    expect(huge.k).toBe(LIMITS.min);
    const c = screenToWorld(huge, { x: 600, y: 400 });
    close(c.x, 100000);
    close(c.y, 1500);
    expect(fit({ x: 0, y: 0, w: 0, h: 0 }, view)).toEqual({ x: 600, y: 400, k: 1 });
    expect(fit({ x: 0, y: 0, w: 200000, h: 3000 }, view, 48, 1, { min: 0.001, max: 2 }).k).toBeLessThan(0.01);
  });

  it('clamps so that at least the margin of content stays on screen', () => {
    const b = { x: 0, y: 0, w: 2000, h: 1000 };
    const far = clampCam({ x: -5000, y: 3000, k: 1 }, b, view);
    expect(worldToScreen(far, { x: b.x + b.w, y: 0 }).x).toBe(80);
    expect(worldToScreen(far, { x: 0, y: b.y }).y).toBe(800 - 80);
    const ok = { x: -300, y: 100, k: 1 };
    expect(clampCam(ok, b, view)).toEqual(ok);
    // Content smaller than the margin stays wholly on screen.
    const tiny = clampCam({ x: -500, y: 0, k: 1 }, { x: 0, y: 0, w: 30, h: 30 }, view);
    expect(tiny.x).toBe(0);
    const tinyR = clampCam({ x: 5000, y: 0, k: 1 }, { x: 0, y: 0, w: 30, h: 30 }, view);
    expect(tinyR.x).toBe(1200 - 30);
  });

  it('clamping is idempotent and random cameras always keep content in view', () => {
    const rand = mulberry32(11);
    for (let i = 0; i < 300; i++) {
      const b = { x: rand() * 1000 - 500, y: rand() * 1000 - 500, w: rand() * 5000, h: rand() * 3000 };
      const cam = { x: rand() * 20000 - 10000, y: rand() * 20000 - 10000, k: 0.15 + rand() * 1.85 };
      const c = clampCam(cam, b, view);
      expect(clampCam(c, b, view)).toEqual(c);
      const s0 = worldToScreen(c, b);
      const s1 = worldToScreen(c, { x: b.x + b.w, y: b.y + b.h });
      const m = (size, v) => Math.min(80, size * c.k, v) - 1e-6;
      expect(Math.min(s1.x, view.w) - Math.max(s0.x, 0)).toBeGreaterThanOrEqual(m(b.w, view.w));
      expect(Math.min(s1.y, view.h) - Math.max(s0.y, 0)).toBeGreaterThanOrEqual(m(b.h, view.h));
    }
  });

  it('centres a box, at the current zoom or a given one', () => {
    const box = { x: 1000, y: 400, w: 248, h: 92 };
    const c = centerOn({ x: 0, y: 0, k: 0.5 }, box, view);
    expect(c.k).toBe(0.5);
    const mid = worldToScreen(c, { x: 1124, y: 446 });
    close(mid.x, 600);
    close(mid.y, 400);
    expect(centerOn({ x: 0, y: 0, k: 0.5 }, box, view, 9).k).toBe(2);
  });
});

describe('ease', () => {
  it('starts at 0, ends at 1, and stays in between', () => {
    expect(ease(0)).toBe(0);
    expect(ease(1)).toBe(1);
    expect(ease(-1)).toBe(0);
    expect(ease(2)).toBe(1);
    expect(ease(NaN)).toBe(0);
  });

  it('rises monotonically and front-loads the motion like cubic-bezier(0.32, 0.72, 0, 1)', () => {
    let prev = 0;
    for (let i = 1; i <= 1000; i++) {
      const v = ease(i / 1000);
      expect(v).toBeGreaterThanOrEqual(prev);
      expect(v).toBeLessThanOrEqual(1);
      prev = v;
    }
    expect(ease(0.5)).toBeGreaterThan(0.85);
    expect(ease(0.1)).toBeGreaterThan(0.1);
  });

  it('matches the curve: x(s) = t gives y(s)', () => {
    const bez = (s, a, b) => 3 * (1 - s) ** 2 * s * a + 3 * (1 - s) * s * s * b + s ** 3;
    for (let i = 1; i < 50; i++) {
      const s = i / 50;
      close(ease(bez(s, 0.32, 0)), bez(s, 0.72, 1), 1e-6);
    }
  });
});

describe('lerpCam', () => {
  const a = { x: 100, y: -50, k: 0.25 };
  const b = { x: -800, y: 300, k: 1.6 };

  it('returns the end cameras exactly', () => {
    expect(lerpCam(a, b, 0)).toEqual(a);
    expect(lerpCam(a, b, 1)).toEqual(b);
    expect(lerpCam(a, b, 0, { w: 1000, h: 800 })).toEqual(a);
    expect(lerpCam(a, b, 1, { w: 1000, h: 800 })).toEqual(b);
  });

  it('moves the zoom evenly in log space', () => {
    close(lerpCam(a, b, 0.5).k, Math.sqrt(a.k * b.k));
    const ks = [0.25, 0.5, 0.75].map((t) => Math.log(lerpCam(a, b, t).k));
    close(ks[1] - ks[0], ks[2] - ks[1]);
  });

  it('moves the world point at the view centre in a straight line', () => {
    const view = { w: 1000, h: 800 };
    const centre = (cam) => screenToWorld(cam, { x: 500, y: 400 });
    const [ca, cb] = [centre(a), centre(b)];
    for (const t of [0.2, 0.5, 0.9]) {
      const c = centre(lerpCam(a, b, t, view));
      close(c.x, ca.x + (cb.x - ca.x) * t, 1e-6);
      close(c.y, ca.y + (cb.y - ca.y) * t, 1e-6);
    }
  });
});

describe('makeCuller', () => {
  it('finds exactly the boxes a brute-force scan finds', () => {
    const rand = mulberry32(99);
    const boxes = new Map();
    for (let i = 0; i < 3000; i++) {
      boxes.set(`b${i}`, { x: rand() * 40000 - 5000, y: rand() * 8000 - 1000, w: 50 + rand() * 300, h: 40 + rand() * 120 });
    }
    for (const bucket of [128, 512, 2048]) {
      const cull = makeCuller(boxes, bucket);
      for (let i = 0; i < 200; i++) {
        const rect = { x: rand() * 45000 - 6000, y: rand() * 9000 - 1500, w: rand() * 6000, h: rand() * 3000 };
        const brute = new Set([...boxes].filter(([, b]) => intersects(b, rect)).map(([k]) => k));
        expect(cull(rect)).toEqual(brute);
      }
      // A rect bigger than the whole index, and none at all.
      expect(cull({ x: -1e9, y: -1e9, w: 2e9, h: 2e9 }).size).toBe(3000);
      expect(cull(null).size).toBe(0);
    }
  });

  it('works on an empty index and on edges that only touch', () => {
    expect(makeCuller(new Map())({ x: 0, y: 0, w: 10, h: 10 }).size).toBe(0);
    const cull = makeCuller(new Map([['a', { x: 0, y: 0, w: 100, h: 100 }]]));
    expect(cull({ x: 100, y: 0, w: 50, h: 50 }).size).toBe(0);
    expect(cull({ x: 99, y: 99, w: 50, h: 50 })).toEqual(new Set(['a']));
  });
});
