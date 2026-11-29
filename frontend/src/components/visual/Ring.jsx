import { useReducedMotion } from '@mantine/hooks';
import { useEffect, useState } from 'react';

/**
 * A ring of arcs over a quiet track, in the manner of Apple's activity rings: a day's work against a shift, the parts
 * of a whole (who is in, late, away), a balance against what was granted.
 *
 * Arcs start at twelve o'clock and run clockwise in the order given, each in its own colour, with rounded ends and a
 * small gap between neighbours. They grow into place when the ring first shows and glide when a value changes; both
 * stop when the device asks for reduced motion. `children` sit in the middle.
 *
 * The ring draws numbers that are always written out as text too (as the children or beside the ring), so the drawing
 * itself is hidden from assistive technology.
 *
 * segments: [{ key, value, color }] with colours as theme variables ('var(--hj-accent)', 'var(--hj-success)', a
 * slot of useVizColors().series), never hex values picked by a page. `total` is the whole the arcs are parts of; it
 * defaults to their sum, so a single arc of 3 out of 8 is { segments: [{ value: 3 }], total: 8 }.
 */
export function Ring({ size = 160, thickness = 12, segments = [], total, track = 'var(--hj-fill)', children, className, style }) {
  const reduced = useReducedMotion(false, { getInitialValueInEffect: false });
  const [shown, setShown] = useState(reduced);
  useEffect(() => {
    if (reduced || typeof requestAnimationFrame !== 'function') {
      setShown(true);
      return undefined;
    }
    // One frame at zero length first, so the arcs grow in rather than appear.
    const id = requestAnimationFrame(() => setShown(true));
    return () => cancelAnimationFrame(id);
  }, [reduced]);

  const mid = size / 2;
  const r = (size - thickness) / 2;
  const c = 2 * Math.PI * r;
  const parts = segments.filter((s) => Number(s.value) > 0);
  const sum = parts.reduce((n, s) => n + Number(s.value), 0);
  const whole = Math.max(Number(total) || 0, sum) || 1;
  // A rounded end reaches half a stroke past the end of its arc, so neighbours keep a gap of a stroke and 3 px.
  const gap = parts.length > 1 ? thickness + 3 : 0;
  let at = 0;
  const arcs = parts.map((s, i) => {
    const len = (Number(s.value) / whole) * c;
    const start = at + gap / 2;
    at += len;
    return { key: s.key ?? i, color: s.color ?? 'var(--hj-accent)', start, len: Math.max(0, len - gap), whole: len >= c - 0.01 };
  });

  return (
    <div className={['hj-ring', className].filter(Boolean).join(' ')} style={{ width: size, height: size, ...style }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true" focusable="false">
        <circle cx={mid} cy={mid} r={r} fill="none" stroke={track} strokeWidth={thickness} />
        <g transform={`rotate(-90 ${mid} ${mid})`}>
          {arcs.map((a) =>
            a.len > 0 ? (
              <circle
                key={a.key}
                className="hj-ring-arc"
                cx={mid}
                cy={mid}
                r={r}
                fill="none"
                stroke={a.color}
                strokeWidth={thickness}
                strokeLinecap={a.whole ? 'butt' : 'round'}
                strokeDasharray={`${shown ? a.len : 0} ${c}`}
                strokeDashoffset={-a.start}
                style={{ opacity: shown ? 1 : 0 }}
              />
            ) : null,
          )}
        </g>
      </svg>
      {children != null ? <div className="hj-ring-centre">{children}</div> : null}
    </div>
  );
}
