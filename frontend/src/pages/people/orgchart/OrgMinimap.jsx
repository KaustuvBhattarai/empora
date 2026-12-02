import { useEffect, useMemo, useRef } from 'react';
import { centerOn, viewRect } from './camera';

const rectPath = (b) => `M${b.x},${b.y}h${b.w}v${b.h}h${-b.w}Z`;

/**
 * The whole chart in miniature at the bottom right, with the part on screen outlined. Drag the outline (or press
 * anywhere) to move there. The outline is written straight to the SVG on each camera frame, outside React. Hidden on
 * small screens (orgchart.css).
 */
export function OrgMinimap({ camera, layout, chain }) {
  const svgRef = useRef(null);
  const viewRef = useRef(null);
  const pad = 40;
  const b = layout.bounds;
  const vb = { x: b.x - pad, y: b.y - pad, w: b.w + pad * 2, h: b.h + pad * 2 };
  const nodes = useMemo(() => [...layout.boxes.values()].map(rectPath).join(''), [layout]);
  const sel = useMemo(
    () =>
      chain
        .map((k) => layout.boxes.get(k))
        .filter(Boolean)
        .map(rectPath)
        .join(''),
    [chain, layout],
  );

  useEffect(() => {
    const draw = (cam, size) => {
      const el = viewRef.current;
      if (!el || !size.w) return;
      const r = viewRect(cam, size);
      el.setAttribute('x', r.x);
      el.setAttribute('y', r.y);
      el.setAttribute('width', r.w);
      el.setAttribute('height', r.h);
    };
    draw(camera.get(), camera.size());
    return camera.subscribe(draw);
  }, [camera, layout]);

  const toWorld = (e) => {
    const svg = svgRef.current;
    const m = svg.getScreenCTM()?.inverse();
    if (!m) return null;
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(m);
    return { x: p.x, y: p.y, w: 0, h: 0 };
  };
  const drag = useRef(false);
  const onDown = (e) => {
    const p = toWorld(e);
    if (!p) return;
    drag.current = true;
    e.currentTarget.setPointerCapture(e.pointerId);
    camera.set(centerOn(camera.get(), p, camera.size()), { animate: true, ms: 360 });
  };
  const onMove = (e) => {
    if (!drag.current) return;
    const p = toWorld(e);
    if (p) camera.set(centerOn(camera.get(), p, camera.size()));
  };
  const onUp = () => {
    drag.current = false;
  };

  return (
    <div className="oc-mini hj-glass-control" aria-hidden data-oc-nodrag>
      <svg
        ref={svgRef}
        viewBox={`${vb.x} ${vb.y} ${vb.w} ${vb.h}`}
        preserveAspectRatio="xMidYMid meet"
        onPointerDown={onDown}
        onPointerMove={onMove}
        onPointerUp={onUp}
        onPointerCancel={onUp}
      >
        <path className="oc-mini-nodes" d={nodes} />
        {sel ? <path className="oc-mini-sel" d={sel} /> : null}
        <rect ref={viewRef} className="oc-mini-view" rx={Math.max(vb.w, vb.h) / 60} />
      </svg>
    </div>
  );
}
