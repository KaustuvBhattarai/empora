import { Skeleton, Tooltip } from '@mantine/core';
import { Fragment } from 'react';
import { BS_MONTH_NAMES_EN } from '@/lib/bs-calendar';
import { addDays, fmtAd, plural, safeAdToBs } from '../../lib/format';
import { ChartCard } from '../charts/ChartCard';
import { useElementWidth } from '../charts/useElementWidth';
import { leaveLanes } from './figures';
import { CornerLink, place } from './Tile';

export const OFF_DAYS = 14;
const LANES = 6;
const WEEKDAY = ['S', 'M', 'T', 'W', 'T', 'F', 'S'];
// Below this width (CSS px) a name sits above its bars, so the fourteen days keep the whole width of a phone.
const STACK_BELOW = 400;

const statusWord = (s) => (s === 'pending' ? 'waiting for approval' : 'approved');

function describe(lane, bar) {
  const when = bar.from === bar.to ? fmtAd(bar.from) : `${fmtAd(bar.from)} to ${fmtAd(bar.to)}`;
  return `${lane.name}: ${when}, ${bar.type}${bar.halfDay ? ' (half day)' : ''}, ${statusWord(bar.status)}`;
}

/** The month names over the strip, each over its run of days; a run too short for its name shows none. */
function monthRuns(bs) {
  const runs = [];
  bs.forEach((d, i) => {
    const last = runs[runs.length - 1];
    if (d && last && last.month === d.month && last.year === d.year) last.span += 1;
    else runs.push({ i, span: 1, month: d?.month, year: d?.year });
  });
  return runs.filter((r) => r.month && r.span >= 3);
}

/**
 * Who's off over the next two weeks: the days across, each person on leave as a quiet bar over their days, an
 * approved leave filled and one waiting for approval outlined. Names are written beside the bars; every leave is also
 * a sentence for screen readers and a row of the card's table view, so nothing rests on the drawing.
 *
 * from: the first day (today); data: the team calendar ({days}); to: the team calendar page, when it may be opened.
 * `own`: the calendar holds only the person's own team (someone without the attendance area sees no one else's leave).
 */
export function WhosOff({ from, data, loading, error, to, own, span }) {
  const [stripRef, stripWidth] = useElementWidth();
  const stacked = stripWidth > 0 && stripWidth < STACK_BELOW;
  const day1 = stacked ? 1 : 2; // the grid column of the first day
  const laneRow = (k) => (stacked ? 4 + 2 * k : 3 + k);
  const lanes = leaveLanes(data?.days, from, OFF_DAYS);
  const shown = lanes.slice(0, LANES);
  const dates = Array.from({ length: OFF_DAYS }, (_, i) => addDays(from, i));
  const bs = dates.map((d) => safeAdToBs(d));
  const offToday = lanes.filter((l) => l.bars.some((b) => b.start === 0)).length;
  const bars = lanes.flatMap((l) => l.bars.map((b) => ({ lane: l, bar: b })));
  const where = own ? ' in your team' : '';
  const subtitle = lanes.length
    ? `${plural(lanes.length, 'person', 'people')}${where} in the next two weeks${offToday ? `, ${offToday} today` : ''}`
    : `The next two weeks${where}`;

  let body;
  if (loading) body = <Skeleton h={136} radius="md" />;
  else if (error) body = <p className="hj-ov-empty">The leave calendar could not be loaded.</p>;
  else if (!lanes.length) body = <p className="hj-ov-empty">No one{where} is off in the next two weeks.</p>;
  else
    body = (
      <>
        <div ref={stripRef} className="hj-ov-off" data-stacked={stacked || undefined} style={{ '--ov-days': OFF_DAYS }} aria-hidden>
          {monthRuns(bs).map((r) => (
            <span key={`${r.year}-${r.month}`} className="hj-ov-off-month" style={{ gridColumn: `${r.i + day1} / span ${r.span}` }}>
              {BS_MONTH_NAMES_EN[r.month - 1]}
            </span>
          ))}
          {stacked ? null : <span className="hj-ov-off-band" style={{ gridColumn: 2, gridRow: `2 / span ${shown.length + 1}` }} />}
          {dates.map((d, i) => (
            <span key={d} className="hj-ov-off-day" data-today={i === 0 || undefined} style={{ gridColumn: i + day1 }}>
              {WEEKDAY[new Date(`${d}T00:00:00Z`).getUTCDay()]}
              <b>{bs[i]?.day ?? Number(d.slice(8, 10))}</b>
            </span>
          ))}
          {shown.map((lane, k) => (
            <Fragment key={lane.employeeId}>
              <span
                className="hj-ov-off-name"
                title={lane.name}
                style={stacked ? { gridRow: laneRow(k) - 1, gridColumn: '1 / -1' } : { gridRow: laneRow(k), gridColumn: 1 }}
              >
                {lane.name}
              </span>
              {lane.bars.map((b) => (
                <Tooltip key={b.start} label={describe(lane, b)}>
                  <span
                    className="hj-ov-off-bar"
                    data-pending={b.status === 'pending' || undefined}
                    data-half={b.halfDay || undefined}
                    style={{ gridRow: laneRow(k), gridColumn: `${b.start + day1} / ${b.end + day1 + 1}` }}
                  />
                </Tooltip>
              ))}
            </Fragment>
          ))}
        </div>
        <ul className="hj-visually-hidden">
          {bars.map(({ lane, bar }) => (
            <li key={`${lane.employeeId}-${bar.start}`}>{describe(lane, bar)}</li>
          ))}
        </ul>
      </>
    );

  return (
    <div className="hj-ov-chart" style={place(span)}>
      <ChartCard
        title="Who's off"
        subtitle={subtitle}
        table={
          bars.length
            ? {
                columns: ['Name', 'From', 'To', 'Leave', 'Status'],
                rows: bars.map(({ lane, bar }) => [
                  lane.name,
                  fmtAd(bar.from),
                  fmtAd(bar.to),
                  `${bar.type}${bar.halfDay ? ' (half day)' : ''}`,
                  bar.status === 'pending' ? 'Waiting for approval' : 'Approved',
                ]),
              }
            : undefined
        }
        footer={
          <div className="hj-ov-off-foot">
            {lanes.length ? (
              <div className="hj-ov-off-key" aria-hidden>
                <span>
                  <i /> Approved
                </span>
                <span>
                  <i data-pending /> Waiting for approval
                </span>
              </div>
            ) : (
              <span />
            )}
            <span className="hj-ov-off-links">
              {lanes.length > LANES ? (
                <span className="hj-ov-sub">{plural(lanes.length - LANES, 'more person', 'more people')}</span>
              ) : null}
              <CornerLink to={to}>Team calendar</CornerLink>
            </span>
          </div>
        }
      >
        {body}
      </ChartCard>
    </div>
  );
}
