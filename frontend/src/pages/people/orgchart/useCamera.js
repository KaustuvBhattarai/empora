import { useEffect, useState } from 'react';
import { clampCam, ease, lerpCam, LIMITS, panBy, zoomAt } from './camera';

/**
 * The org chart's camera: pan, zoom and pinch over one transformed "world" layer. It lives outside React: a pointer or
 * wheel event computes the next camera, and the next animation frame writes only the world's transform and the dotted
 * grid's size and offset. React hears about it through `subscribe`, at most once a frame, and only the parts of the page
 * that need to (the zoom label, the minimap, level of detail and culling).
 *
 * - One pointer pans after a 4 px drag (a shorter press stays a click); two pointers pinch.
 * - Ctrl or Cmd with the wheel, and a trackpad pinch (which browsers send as a Ctrl wheel), zoom at the cursor; a plain
 *   wheel pans, as a trackpad's two-finger scroll does in a map.
 * - `will-change: transform` is set only while the camera moves, so text is drawn crisp again when it stops.
 * - Under prefers-reduced-motion every move is a jump.
 */

const GRID = 24; // world px between the dots at 100%
const DRAG = 4;
const IDLE_MS = 160;

const reduced = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
const same = (a, b) => Math.abs(a.x - b.x) < 0.01 && Math.abs(a.y - b.y) < 0.01 && Math.abs(a.k - b.k) < 1e-5;

export function createCamera() {
  let cam = { x: 0, y: 0, k: 1 };
  let size = { w: 0, h: 0 };
  // How far the zoom goes: a small chart stops where its names can still be read (camera.limitsFor).
  let limits = LIMITS;
  let bounds = null;
  let viewport = null;
  let world = null;
  let grid = null;
  let frame = 0;
  let tween = null;
  let idle = 0;
  let moving = false;
  const listeners = new Set();
  const sizeListeners = new Set();

  const write = () => {
    frame = 0;
    if (tween) {
      const t = Math.min(1, (performance.now() - tween.t0) / tween.ms);
      cam = lerpCam(tween.from, tween.to, ease(t), size);
      if (t >= 1) {
        cam = tween.to;
        const done = tween.done;
        tween = null;
        done?.();
      } else frame = requestAnimationFrame(write);
    }
    if (world) {
      world.style.transform = `translate3d(${cam.x}px, ${cam.y}px, 0) scale(${cam.k})`;
      // Compact cards size their names from the zoom, so a name reads the same on screen however far out.
      world.style.setProperty('--oc-k', String(cam.k));
    }
    if (grid) {
      // The dots scale with the zoom but stay between 12 and 48 px apart: a new, wider grid takes over as they crowd.
      let s = GRID * cam.k;
      while (s < 12) s *= 2;
      while (s > 48) s /= 2;
      grid.style.backgroundSize = `${s}px ${s}px`;
      grid.style.backgroundPosition = `${cam.x % s}px ${cam.y % s}px`;
    }
    for (const fn of listeners) fn(cam, size);
  };
  const schedule = () => {
    if (!frame) frame = requestAnimationFrame(write);
  };
  const markMoving = () => {
    if (!moving && world) {
      moving = true;
      world.style.willChange = 'transform';
      viewport?.setAttribute('data-moving', '');
    }
    clearTimeout(idle);
    idle = setTimeout(() => {
      if (tween) return markMoving();
      moving = false;
      if (world) world.style.willChange = '';
      viewport?.removeAttribute('data-moving');
    }, IDLE_MS);
  };
  const clamp = (c) => (bounds && size.w ? clampCam(c, bounds, size) : c);

  const api = {
    get: () => cam,
    size: () => size,
    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    onResize(fn) {
      sizeListeners.add(fn);
      return () => sizeListeners.delete(fn);
    },
    setBounds(b) {
      bounds = b;
    },
    setLimits(l) {
      limits = l;
    },
    /** Move the camera. `animate`: ease there (ms, default 420); a jump under reduced motion. `free`: skip the clamp. */
    set(next, { animate = false, ms = 420, free = false, done } = {}) {
      const to = free ? next : clamp(next);
      if (tween) {
        tween = null;
      }
      if (!animate || reduced() || same(cam, to)) {
        cam = to;
        markMoving();
        schedule();
        done?.();
        return;
      }
      tween = { from: cam, to, t0: performance.now(), ms, done };
      markMoving();
      schedule();
    },
    stop() {
      tween = null;
    },
    zoomBy(factor, point, opts = { animate: true, ms: 260 }) {
      const p = point ?? { x: size.w / 2, y: size.h / 2 };
      const base = tween ? tween.to : cam;
      api.set(zoomAt(base, p, factor, limits), opts);
    },
    attach(vp, wd, gd) {
      viewport = vp;
      world = wd;
      grid = gd;
      if (!vp) return () => undefined;
      const ro = new ResizeObserver(([e]) => {
        const r = e.contentRect;
        // Full screen and window resizes keep what was in the middle of the view in the middle.
        if (size.w && size.h && !tween) cam = { ...cam, x: cam.x + (r.width - size.w) / 2, y: cam.y + (r.height - size.h) / 2 };
        size = { w: r.width, h: r.height };
        for (const fn of sizeListeners) fn(size);
        schedule();
      });
      ro.observe(vp);

      const pointers = new Map();
      let gesture = null;
      let suppressClick = false;
      const local = (e) => {
        const r = vp.getBoundingClientRect();
        return { x: e.clientX - r.left, y: e.clientY - r.top };
      };
      const twoPoints = () => {
        const [a, b] = [...pointers.values()];
        return { mid: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }, dist: Math.hypot(a.x - b.x, a.y - b.y) || 1 };
      };
      const down = (e) => {
        if (e.pointerType === 'mouse' && e.button !== 0) return;
        if (e.target.closest?.('[data-oc-nodrag]')) return;
        suppressClick = false;
        tween = null;
        pointers.set(e.pointerId, local(e));
        if (pointers.size === 1) gesture = { kind: 'press', start: local(e), cam, id: e.pointerId };
        else if (pointers.size === 2) {
          const { mid, dist } = twoPoints();
          gesture = { kind: 'pinch', mid, dist, cam };
          for (const id of pointers.keys()) vp.setPointerCapture?.(id);
        }
      };
      const move = (e) => {
        if (!pointers.has(e.pointerId) || !gesture) return;
        const p = local(e);
        pointers.set(e.pointerId, p);
        if (gesture.kind === 'press') {
          if (Math.hypot(p.x - gesture.start.x, p.y - gesture.start.y) < DRAG) return;
          gesture.kind = 'pan';
          suppressClick = true;
          vp.setPointerCapture?.(e.pointerId);
          vp.setAttribute('data-panning', '');
        }
        if (gesture.kind === 'pan') {
          cam = clamp(panBy(gesture.cam, p.x - gesture.start.x, p.y - gesture.start.y));
          markMoving();
          schedule();
        } else if (gesture.kind === 'pinch' && pointers.size >= 2) {
          const { mid, dist } = twoPoints();
          const panned = panBy(gesture.cam, mid.x - gesture.mid.x, mid.y - gesture.mid.y);
          cam = clamp(zoomAt(panned, mid, dist / gesture.dist, limits));
          suppressClick = true;
          markMoving();
          schedule();
        }
      };
      const up = (e) => {
        if (!pointers.has(e.pointerId)) return;
        pointers.delete(e.pointerId);
        vp.releasePointerCapture?.(e.pointerId);
        if (pointers.size === 1 && gesture?.kind === 'pinch') {
          // One finger left after a pinch: it carries on panning from where it is.
          const [[id, p]] = [...pointers.entries()];
          gesture = { kind: 'pan', start: p, cam, id };
        } else if (!pointers.size) {
          gesture = null;
          vp.removeAttribute('data-panning');
        }
      };
      const click = (e) => {
        if (suppressClick) {
          e.stopPropagation();
          e.preventDefault();
          suppressClick = false;
        }
      };
      const wheel = (e) => {
        e.preventDefault();
        tween = null;
        const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? size.h : 1;
        let dx = e.deltaX * unit;
        let dy = e.deltaY * unit;
        if (e.ctrlKey || e.metaKey) {
          const d = Math.max(-40, Math.min(40, dy));
          cam = clamp(zoomAt(cam, local(e), Math.exp(-d * 0.0125), limits));
        } else {
          if (e.shiftKey && !dx) [dx, dy] = [dy, 0];
          cam = clamp(panBy(cam, -dx, -dy));
        }
        markMoving();
        schedule();
      };
      vp.addEventListener('pointerdown', down);
      vp.addEventListener('pointermove', move);
      vp.addEventListener('pointerup', up);
      vp.addEventListener('pointercancel', up);
      vp.addEventListener('click', click, true);
      vp.addEventListener('wheel', wheel, { passive: false });
      // Safari's trackpad pinch: gesture events instead of a Ctrl wheel.
      let g0 = null;
      const gstart = (e) => {
        e.preventDefault();
        g0 = { cam, scale: 1 };
      };
      const gchange = (e) => {
        e.preventDefault();
        if (!g0) return;
        cam = clamp(zoomAt(g0.cam, local(e), e.scale, limits));
        markMoving();
        schedule();
      };
      vp.addEventListener('gesturestart', gstart);
      vp.addEventListener('gesturechange', gchange);
      return () => {
        ro.disconnect();
        cancelAnimationFrame(frame);
        frame = 0;
        clearTimeout(idle);
        vp.removeEventListener('pointerdown', down);
        vp.removeEventListener('pointermove', move);
        vp.removeEventListener('pointerup', up);
        vp.removeEventListener('pointercancel', up);
        vp.removeEventListener('click', click, true);
        vp.removeEventListener('wheel', wheel);
        vp.removeEventListener('gesturestart', gstart);
        vp.removeEventListener('gesturechange', gchange);
      };
    },
  };
  return api;
}

/** The camera for one canvas. Attach it with `camera.attach(viewport, world, grid)` in an effect. */
export function useCamera() {
  const [camera] = useState(createCamera);
  return camera;
}

/** The camera's zoom (k), re-read at most once a frame. */
export function useZoom(camera) {
  const [k, setK] = useState(() => camera.get().k);
  useEffect(() => camera.subscribe((c) => setK((prev) => (Math.abs(prev - c.k) > 1e-4 ? c.k : prev))), [camera]);
  return k;
}
