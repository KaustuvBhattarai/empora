import { Tooltip } from '@mantine/core';
import { IconChevronRight } from '@tabler/icons-react';
import { useId } from 'react';
import { Link } from 'react-router-dom';
import { fmtAd } from '../../lib/format';
import { useElementWidth } from '../charts/useElementWidth';
import { CountUp } from '../visual/CountUp';
import { Ring } from '../visual/Ring';
import { compactCount, ringParts } from './figures';
import { Sparkline } from './Sparkline';
import { Tile, TileHead } from './Tile';

// What each number counts: a tooltip on the row, and the row's description for screen readers.
const HELP = {
  in: 'People whose day counts as present: at work, working from home, on a half day, or in and not yet out.',
  late: 'People who clocked in today after their own shift start plus its grace minutes. They are counted among those in.',
  absent: 'People whose day today is marked absent. Someone not in yet is counted only once their day is worked out.',
  leave: 'People on leave for the whole day. Someone on a half-day leave who came in is counted as in.',
  notIn: 'People expected at work today who have not clocked in yet, including anyone already marked absent.',
};

const percent = (n) => `${Math.round(n)}%`;
// The tile's body width (CSS px) from which the legend sits beside the ring: the 27rem of overview.css.
const SIDE_BY_SIDE = 432;

/**
 * One part of the day: its colour, its name and its number. A part with people behind it opens them. `nested` sets
 * the row under the one before it (the late are among those in); `quiet` is a count that is not an arc of the ring.
 */
function LegendRow({ id, label, note, value, color, to, nested, quiet }) {
  const descId = useId();
  const body = (
    <>
      <span className="hj-ov-key" style={quiet ? undefined : { background: color }} data-blank={quiet || undefined} aria-hidden />
      <span className="hj-ov-legend-label">
        {label}
        {note ? <small> {note}</small> : null}
      </span>
      <span className="hj-ov-legend-value">
        <CountUp value={value} format={compactCount} />
      </span>
      <IconChevronRight className="hj-ov-legend-go" size={16} stroke={1.8} aria-hidden />
    </>
  );
  const attrs = { className: 'hj-ov-legend-row', 'data-quiet': quiet || undefined, 'data-nested': nested || undefined };
  const row = to ? (
    <Link to={to} {...attrs} data-link aria-describedby={descId}>
      {body}
      <span id={descId} hidden>
        {HELP[id]}
      </span>
    </Link>
  ) : (
    <div {...attrs}>
      {body}
      <span className="hj-visually-hidden">{HELP[id]}</span>
    </div>
  );
  return (
    <li>
      <Tooltip label={HELP[id]} maw={300} position="top-start" openDelay={400}>
        {row}
      </Tooltip>
    </li>
  );
}

/**
 * The hero of the Overview: today's attendance as a ring of the active headcount, in the manner of Apple's activity
 * rings. The arcs are the people in on time, in late, absent and on leave (status colours; leave as information), the
 * headcount is the one large figure in the middle, and the legend writes every number out and opens the people
 * behind it. Under it, the attendance rate of the past working week as a quiet line.
 *
 * parts: figures.js dayParts; week: figures.js rateWeek; links: where each part opens (undefined: no link).
 */
export function TodayTile({ parts, week, links, asOf, span }) {
  // The ring takes a little under half the tile beside its legend, and most of a phone's width above it.
  const [bodyRef, bodyWidth] = useElementWidth();
  let size = 196;
  if (bodyWidth >= SIDE_BY_SIDE) size = Math.round(Math.min(240, Math.max(184, bodyWidth * 0.5)));
  else if (bodyWidth) size = Math.min(208, bodyWidth);
  const thickness = Math.max(14, Math.round(size * 0.08));
  // The ring leaves a stroke and 3 px between arcs (visual/Ring); a part keeps a few pixels beyond that.
  const smallest = (thickness + 6) / (Math.PI * (size - thickness));
  const segments = ringParts(
    [
      { key: 'onTime', value: parts.onTime, color: 'var(--hj-success)' },
      { key: 'late', value: parts.late, color: 'var(--hj-warning)' },
      { key: 'absent', value: parts.absent, color: 'var(--hj-danger)' },
      { key: 'leave', value: parts.onLeave, color: 'var(--hj-info)' },
    ],
    parts.headcount,
    smallest,
  );
  const open = (n, to) => (n > 0 ? to : undefined);
  const spokenWeek = week.points.length
    ? `Attendance rate on the last ${week.points.length} working days: ${week.points
        .map((p) => `${fmtAd(p.date)} ${percent(p.value)}`)
        .join(', ')}; average ${percent(week.average)}.`
    : '';
  return (
    <Tile span={span} className="hj-ov-today">
      <TileHead title="Attendance today" subtitle={asOf ? `As of ${asOf}` : undefined} />
      <div className="hj-ov-today-body" ref={bodyRef}>
        <Ring size={size} thickness={thickness} segments={segments} total={parts.headcount} className="hj-ov-ring">
          <span>
            <span className="hj-figure hj-ov-hero" data-large={size >= 212 || undefined}>
              <CountUp value={parts.headcount} format={compactCount} />
            </span>
            <span className="hj-ov-hero-label">active employees</span>
          </span>
        </Ring>
        <ul className="hj-ov-legend">
          <LegendRow id="in" label="In" value={parts.present} color="var(--hj-success)" to={open(parts.present, links.in)} />
          <LegendRow
            id="late"
            label="Late"
            note="of those in"
            value={parts.late}
            color="var(--hj-warning)"
            to={open(parts.late, links.late)}
            nested
          />
          <LegendRow id="absent" label="Absent" value={parts.absent} color="var(--hj-danger)" to={open(parts.absent, links.absent)} />
          <LegendRow id="leave" label="On leave" value={parts.onLeave} color="var(--hj-info)" to={open(parts.onLeave, links.leave)} />
          <LegendRow id="notIn" label="Not clocked in yet" value={parts.notIn} quiet to={open(parts.notIn, links.notIn)} />
        </ul>
      </div>
      {week.points.length > 1 ? (
        <div className="hj-ov-week">
          <div className="hj-ov-week-label">
            <div className="hj-ov-title">Attendance rate</div>
            <div className="hj-ov-sub">Last {week.points.length} working days</div>
          </div>
          <div className="hj-ov-week-spark">
            <Sparkline values={week.points.map((p) => p.value)} height={36} zero={false} />
          </div>
          <div className="hj-ov-week-figure" aria-hidden>
            <b>
              <CountUp value={week.average} format={percent} />
            </b>
            <span>average</span>
          </div>
          <span className="hj-visually-hidden">{spokenWeek}</span>
        </div>
      ) : null}
    </Tile>
  );
}
