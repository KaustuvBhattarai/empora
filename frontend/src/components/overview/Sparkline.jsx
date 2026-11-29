import { useId } from 'react';
import { useElementWidth } from '../charts/useElementWidth';
import { sparkGeometry } from './figures';

/**
 * A small trend line in a tile: a quiet line in the de-emphasis colour with only the last point, the current day,
 * in the accent (docs/design-system.md, "Charts"; the stat tile of the charting method). It is drawn at the width it
 * is given, so the stroke stays 2 px and the point round. The numbers are written out for screen readers by the tile
 * around it, so the drawing itself is hidden from assistive technology.
 *
 * `zero`: start the scale at zero (counts); a rate uses its own range.
 */
export function Sparkline({ values, height = 32, zero = true }) {
  const [ref, width] = useElementWidth();
  const uid = useId().replace(/[^a-zA-Z0-9]/g, '');
  const g = sparkGeometry(values, { width, height, pad: 4, zero });
  return (
    <div ref={ref} style={{ height }} aria-hidden="true">
      {g ? (
        <svg className="hj-ov-spark" width={width} height={height} viewBox={`0 0 ${width} ${height}`} focusable="false">
          <defs>
            <linearGradient id={`${uid}w`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="var(--hj-line-strong)" stopOpacity={0.22} />
              <stop offset="1" stopColor="var(--hj-line-strong)" stopOpacity={0} />
            </linearGradient>
          </defs>
          <path d={`${g.d} L${g.last.x},${height} L${g.first.x},${height} Z`} fill={`url(#${uid}w)`} stroke="none" />
          <path d={g.d} fill="none" stroke="var(--hj-line-strong)" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
          <circle cx={g.last.x} cy={g.last.y} r={4} fill="var(--hj-accent)" stroke="var(--hj-surface)" strokeWidth={2} />
        </svg>
      ) : null}
    </div>
  );
}
