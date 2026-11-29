import { ActionIcon, Button, Group, Loader, SegmentedControl, Slider, Stack, Text, VisuallyHidden } from '@mantine/core';
import { IconMinus, IconPlus } from '@tabler/icons-react';
import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { toast } from '../lib/toast';

/** The side of the circle image the cropper makes, in px: sharp at the switcher's sizes on any screen. */
const OUT = 256;
/** The server keeps a data URL of at most 200,000 characters: a PNG longer than this is made again as a JPEG. */
const MAX_CHARS = 190_000;
/** The room around the circle on the stage, as a share of the stage's side. */
const MARGIN = 0.07;
const ZOOM_MAX = 4;

/** What shows through a logo's transparent parts, and around it when it is zoomed out. */
const BACKGROUNDS = [
  { label: 'White', value: '#ffffff' },
  { label: 'Black', value: '#000000' },
];

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

/*
 * The view: the picture's size in its own pixels (w, h), its zoom and its centre (x, y). Zoom 1 makes the picture's
 * shorter side as long as the circle is wide; x and y are measured from the circle's centre in circle diameters.
 */

/** The zoom at which the whole picture fits inside the circle. */
const fitZoom = (w, h) => Math.min(w, h) / Math.hypot(w, h);
const minZoom = (w, h) => 0.8 * fitZoom(w, h);
/** A square-ish logo starts filling the circle; a wide or tall one starts whole inside it. */
const startZoom = (w, h) => (Math.max(w, h) / Math.min(w, h) <= 1.25 ? 1 : 0.92 * fitZoom(w, h));

/**
 * The view at `zoom` (kept within its bounds), zoomed about the circle's centre, with the picture moved no further
 * than keeps the circle's centre on it.
 */
function settle(v, zoom = v.zoom) {
  const z = clamp(zoom, minZoom(v.w, v.h), ZOOM_MAX);
  const k = z / v.zoom;
  const m = Math.min(v.w, v.h);
  const hx = (v.w * z) / (2 * m);
  const hy = (v.h * z) / (2 * m);
  return { ...v, zoom: z, x: clamp(v.x * k, -hx, hx), y: clamp(v.y * k, -hy, hy) };
}

/**
 * Draw the circle's part of the picture, `size` px wide, on the background, clipped to the circle; `square` leaves the
 * corners filled (a JPEG has no transparency).
 */
function paint(ctx, size, img, v, background, square = false) {
  const scale = (v.zoom * size) / Math.min(v.w, v.h);
  const dw = v.w * scale;
  const dh = v.h * scale;
  ctx.clearRect(0, 0, size, size);
  ctx.save();
  if (!square) {
    ctx.beginPath();
    ctx.arc(size / 2, size / 2, size / 2, 0, Math.PI * 2);
    ctx.clip();
  }
  ctx.fillStyle = background;
  ctx.fillRect(0, 0, size, size);
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(img, size / 2 + v.x * size - dw / 2, size / 2 + v.y * size - dh / 2, dw, dh);
  ctx.restore();
}

/**
 * Crop a logo to a circle: the company switcher shows exactly this circle. The picture moves under a round window
 * (drag it, or use the arrow keys) and zooms with the slider, the wheel, a pinch, or the + and - keys. `onDone`
 * receives the circle as a PNG data URL, OUT px square with transparent corners.
 */
export function LogoCropper({ src, onCancel, onDone }) {
  const stage = useRef(null);
  const big = useRef(null);
  const small = useRef(null);
  const pointers = useRef(new Map());
  const pinch = useRef(null);
  const hint = useId();
  const [side, setSide] = useState(300);
  const [img, setImg] = useState(null);
  const [view, setView] = useState(null);
  const [background, setBackground] = useState(BACKGROUNDS[0].value);
  const [failed, setFailed] = useState(false);
  const [dragging, setDragging] = useState(false);

  useEffect(() => {
    let alive = true;
    const el = new Image();
    el.decoding = 'async';
    el.onload = () => {
      if (!alive) return;
      // An SVG without a size of its own reports none: give it one (it is drawn at any size anyway).
      const w = el.naturalWidth || 512;
      const h = el.naturalHeight || 512;
      setImg(el);
      setView({ w, h, zoom: startZoom(w, h), x: 0, y: 0 });
    };
    el.onerror = () => {
      if (alive) setFailed(true);
    };
    el.src = src;
    return () => {
      alive = false;
    };
  }, [src]);

  // The stage is as wide as the dialog allows (at most 300 px): the circle follows its measured side.
  useLayoutEffect(() => {
    const el = stage.current;
    if (!el) return undefined;
    const measure = () => setSide(el.clientWidth || 300);
    measure();
    if (typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // The wheel zooms. Its listener is not passive, so the dialog does not scroll instead.
  useEffect(() => {
    const el = stage.current;
    if (!el) return undefined;
    const onWheel = (e) => {
      e.preventDefault();
      setView((v) => (v ? settle(v, v.zoom * Math.exp(-e.deltaY * 0.0015)) : v));
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, []);

  // The previews: the circle as it will be, at the size of the drawer's switcher and of the toolbar's.
  useEffect(() => {
    if (!img || !view) return undefined;
    const frame = window.requestAnimationFrame(() => {
      for (const [canvas, size] of [
        [big.current, 64],
        [small.current, 26],
      ]) {
        if (!canvas) continue;
        const px = Math.round(size * (window.devicePixelRatio || 1));
        if (canvas.width !== px) {
          canvas.width = px;
          canvas.height = px;
        }
        const ctx = canvas.getContext('2d');
        if (ctx) paint(ctx, px, img, view, background);
      }
    });
    return () => window.cancelAnimationFrame(frame);
  }, [img, view, background]);

  const D = side * (1 - 2 * MARGIN);
  const zoomBy = (f) => setView((v) => (v ? settle(v, v.zoom * f) : v));
  const moveBy = (dx, dy) => setView((v) => (v ? settle({ ...v, x: v.x + dx, y: v.y + dy }) : v));

  const onPointerDown = (e) => {
    if (!view) return;
    e.currentTarget.setPointerCapture?.(e.pointerId);
    const p = pointers.current;
    p.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (p.size === 2) {
      const [a, b] = [...p.values()];
      pinch.current = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, zoom: view.zoom };
    }
    setDragging(true);
  };
  const onPointerMove = (e) => {
    const p = pointers.current;
    const prev = p.get(e.pointerId);
    if (!prev) return;
    p.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (p.size === 1) {
      moveBy((e.clientX - prev.x) / D, (e.clientY - prev.y) / D);
    } else if (p.size === 2 && pinch.current) {
      const [a, b] = [...p.values()];
      const { d, zoom } = pinch.current;
      setView((v) => (v ? settle(v, (zoom * Math.hypot(a.x - b.x, a.y - b.y)) / d) : v));
    }
  };
  const onPointerEnd = (e) => {
    pointers.current.delete(e.pointerId);
    pinch.current = null;
    if (!pointers.current.size) setDragging(false);
  };
  const onKeyDown = (e) => {
    const step = e.shiftKey ? 0.1 : 0.02;
    const moves = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    if (moves[e.key]) moveBy(...moves[e.key]);
    else if (e.key === '+' || e.key === '=') zoomBy(1.1);
    else if (e.key === '-' || e.key === '_') zoomBy(1 / 1.1);
    else return;
    e.preventDefault();
  };

  const done = () => {
    try {
      const canvas = document.createElement('canvas');
      canvas.width = OUT;
      canvas.height = OUT;
      const ctx = canvas.getContext('2d');
      paint(ctx, OUT, img, view, background);
      let url = canvas.toDataURL('image/png');
      if (url.length > MAX_CHARS) {
        paint(ctx, OUT, img, view, background, true);
        url = canvas.toDataURL('image/jpeg', 0.9);
      }
      onDone(url);
    } catch (ex) {
      toast.err(ex, 'Could not crop this image');
    }
  };

  const scale = view ? (view.zoom * D) / Math.min(view.w, view.h) : 0;
  const iw = view ? view.w * scale : 0;
  const ih = view ? view.h * scale : 0;
  const inset = (side - D) / 2;
  const circle = { left: inset, top: inset, width: D, height: D };

  return (
    <Stack gap="md">
      <Text size="sm" c="dimmed">
        Drag the logo into place and zoom until it sits well in the circle. The company switcher shows exactly this circle; payslips and
        letters keep the whole logo.
      </Text>
      <div
        ref={stage}
        className="hj-crop-stage"
        data-dragging={dragging || undefined}
        role="group"
        aria-label="Logo in the circle"
        aria-describedby={hint}
        tabIndex={0}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerEnd}
        onPointerCancel={onPointerEnd}
        onKeyDown={onKeyDown}
      >
        <div className="hj-crop-ground" style={{ ...circle, background }} />
        {view ? (
          <img
            src={src}
            alt=""
            draggable={false}
            style={{
              width: iw,
              height: ih,
              transform: `translate(${side / 2 + view.x * D - iw / 2}px, ${side / 2 + view.y * D - ih / 2}px)`,
            }}
          />
        ) : null}
        <div className="hj-crop-window" style={circle} />
        {!view && !failed ? (
          <div className="hj-crop-wait">
            <Loader size="sm" color="gray" />
          </div>
        ) : null}
      </div>
      <VisuallyHidden id={hint}>Drag to move the logo. The arrow keys move it too; plus and minus zoom.</VisuallyHidden>
      {failed ? (
        <Text size="sm" c="red" role="alert">
          This image could not be read. Choose another file.
        </Text>
      ) : null}
      <Group gap="xs" wrap="nowrap">
        <ActionIcon variant="subtle" color="gray" onClick={() => zoomBy(1 / 1.25)} aria-label="Zoom out" disabled={!view}>
          <IconMinus size={16} stroke={1.8} />
        </ActionIcon>
        <Slider
          style={{ flex: 1 }}
          min={view ? Math.log(minZoom(view.w, view.h)) : -1}
          max={Math.log(ZOOM_MAX)}
          step={0.001}
          value={view ? Math.log(view.zoom) : 0}
          onChange={(l) => setView((v) => (v ? settle(v, Math.exp(l)) : v))}
          label={null}
          thumbLabel="Zoom"
          disabled={!view}
        />
        <ActionIcon variant="subtle" color="gray" onClick={() => zoomBy(1.25)} aria-label="Zoom in" disabled={!view}>
          <IconPlus size={16} stroke={1.8} />
        </ActionIcon>
      </Group>
      <Group justify="space-between" align="center" gap="sm">
        <Group gap="sm" wrap="nowrap">
          <Text size="sm" fw={500} id={`${hint}-bg`}>
            Background
          </Text>
          <SegmentedControl size="xs" data={BACKGROUNDS} value={background} onChange={setBackground} aria-labelledby={`${hint}-bg`} />
        </Group>
        <Group gap="sm" wrap="nowrap" aria-hidden>
          <canvas ref={big} className="hj-crop-preview" style={{ width: 64, height: 64 }} />
          <canvas ref={small} className="hj-crop-preview" style={{ width: 26, height: 26 }} />
        </Group>
      </Group>
      <Group justify="flex-end" gap="sm">
        <Button variant="default" onClick={onCancel}>
          Cancel
        </Button>
        <Button onClick={done} disabled={!view}>
          Use this crop
        </Button>
      </Group>
    </Stack>
  );
}
