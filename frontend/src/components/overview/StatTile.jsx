import { Tooltip } from '@mantine/core';
import { useId } from 'react';
import { CountUp } from '../visual/CountUp';
import { fmtAd } from '../../lib/format';
import { compactCount } from './figures';
import { Sparkline } from './Sparkline';
import { Go, Tile } from './Tile';

/**
 * One headline number as a tile (the stat tile of the charting method): a label in sentence case, the figure, a line
 * of context, and, where there is a daily series, the trend of the last working days as a quiet line with today's
 * point in the accent. With `to` the whole tile opens the records behind the number; `help` defines the number (a
 * tooltip, and the link's description for screen readers, with the trend written out).
 *
 * `dot`: a status colour for a label that names a state (late, absent), the same as its part of the ring of the day.
 * `trend`: [{date, value}], oldest first, ending today; `format` writes the figure (by default a count, shortened above 9,999).
 */
export function StatTile({ label, value, unit, hint, dot, icon: Icon, help, to, trend, trendLabel, format = compactCount, span }) {
  const descId = useId();
  const shown = trend && trend.length > 1 ? trend : null;
  const spoken = shown ? `${trendLabel}: ${shown.map((p) => `${fmtAd(p.date)} ${format(p.value)}`).join(', ')}.` : '';
  const description = [help, spoken].filter(Boolean).join(' ');
  const tile = (
    <Tile to={to} span={span} className="hj-ov-stat" aria-describedby={to && description ? descId : undefined}>
      <span className="hj-ov-stat-label">
        {dot ? <span className="hj-ov-key" style={{ background: dot }} aria-hidden /> : null}
        {Icon ? <Icon size={16} stroke={1.7} aria-hidden /> : null}
        <span>{label}</span>
      </span>
      <span className="hj-ov-value">
        <CountUp value={value} format={format} />
        {unit ? <small>{unit}</small> : null}
      </span>
      {hint ? <span className="hj-ov-hint">{hint}</span> : null}
      {shown ? (
        <span className="hj-ov-trend">
          <Sparkline values={shown.map((p) => p.value)} />
          <span className="hj-ov-trend-caption">{trendLabel}</span>
        </span>
      ) : null}
      {/* A link reads its description apart from its name; a plain tile reads it as text. */}
      {description ? (
        to ? (
          <span id={descId} hidden>
            {description}
          </span>
        ) : (
          <span className="hj-visually-hidden">{description}</span>
        )
      ) : null}
      {to ? <Go /> : null}
    </Tile>
  );
  if (!help) return tile;
  return (
    <Tooltip label={help} maw={300} position="top-start" openDelay={400}>
      {tile}
    </Tooltip>
  );
}
