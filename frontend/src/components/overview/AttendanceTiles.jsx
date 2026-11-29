import { Anchor } from '@mantine/core';
import { IconArrowUpRight } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { bsMonthLabel, fmtAd, fmtMoney, fmtTime, plural } from '../../lib/format';
import { ArrivalsRibbon } from '../ArrivalsRibbon';
import { ColumnChart } from '../charts/Charts';
import { ChartCard } from '../charts/ChartCard';
import { PersonAvatar } from '../people/PersonAvatar';
import { liveStatus, StatusBadge } from '../StatusBadge';
import { CountUp } from '../visual/CountUp';
import { place, Tile, TileHead } from './Tile';

const percent = (n) => `${Math.round(n)}%`;

/**
 * The day's arrivals as one ribbon per shift (components/ArrivalsRibbon), with every first clock-in in the card's
 * table view. Shift Schedule › Dashboard links here as /overview#arrivals.
 */
export function ArrivalsTile({ arrivals, team, span }) {
  const shiftOf = new Map(arrivals.shifts.map((s) => [s.id ?? null, s.id ? (s.name ?? s.code) : 'No shift assigned']));
  return (
    <div className="hj-ov-chart" style={place(span)}>
      <ChartCard
        id="arrivals"
        title="Arrivals today"
        subtitle="Each mark is one person's first clock-in, on the shift they work today."
        table={
          arrivals.marks.length
            ? {
                columns: ['Name', 'Shift', 'First clock-in', 'Late by'],
                rows: arrivals.marks.map((m) => [
                  m.name,
                  shiftOf.get(m.shiftId ?? null) ?? '—',
                  fmtTime(m.at),
                  m.lateMin > 0 ? plural(m.lateMin, 'minute') : '—',
                ]),
              }
            : undefined
        }
        footer={
          team ? (
            <div className="hj-ov-foot" style={{ marginTop: 16 }}>
              <Anchor component={Link} to="/attendance" size="sm" fw={500}>
                Open the list
              </Anchor>
            </div>
          ) : null
        }
      >
        <ArrivalsRibbon shifts={arrivals.shifts} marks={arrivals.marks} />
      </ChartCard>
    </div>
  );
}

/**
 * The attendance rate of each of the last days as columns, with the average of the working days above them. A day
 * without a working day has no column; with `hrefFor` each column opens that day's attendance.
 */
export function RateTile({ points, hrefFor, span }) {
  const values = points.map((p) => p.value).filter((v) => v !== null);
  const avg = values.length ? values.reduce((a, b) => a + b, 0) / values.length : null;
  const describe = (i) => {
    const p = points[i];
    if (p.value === null) return `${fmtAd(p.date)}: no working day`;
    return `${fmtAd(p.date)}: ${p.value}%${hrefFor ? ". Open that day's attendance" : ''}`;
  };
  return (
    <div className="hj-ov-chart" style={place(span)}>
      <ChartCard
        title="Attendance rate"
        subtitle={points.length ? `${fmtAd(points[0].date)} to ${fmtAd(points[points.length - 1].date)}` : 'No data yet'}
        table={
          points.length
            ? { columns: ['Date', 'Attendance rate'], rows: points.map((p) => [fmtAd(p.date), p.value === null ? null : `${p.value}%`]) }
            : undefined
        }
      >
        {avg !== null ? (
          <div className="hj-ov-rate-avg">
            <b>
              <CountUp value={avg} format={percent} />
            </b>
            <span>average of the working days</span>
          </div>
        ) : null}
        {points.length ? (
          <ColumnChart
            labels={points.map((p) => fmtAd(p.date).replace(/ \d{4}$/, ''))}
            series={[{ key: 'value', label: 'Attendance rate', values: points.map((p) => p.value) }]}
            max={100}
            suffix="%"
            height={190}
            ariaLabel="Attendance rate"
            columnLabel={describe}
            hrefFor={hrefFor ? (i) => (points[i].value === null ? null : hrefFor(points[i])) : undefined}
          />
        ) : (
          <p className="hj-ov-empty">The rate shows once a working day has been worked out.</p>
        )}
      </ChartCard>
    </div>
  );
}

/** The latest clock-ins, newest first: who, their status now and the time. */
export function LatestTile({ marks, today, canOpen, span }) {
  const recent = [...marks].reverse().slice(0, 6);
  return (
    <Tile span={span}>
      <TileHead title="Latest clock-ins" subtitle={`${plural(marks.length, 'clock-in')} so far today`} />
      {recent.length === 0 ? (
        <p className="hj-ov-empty">No one has clocked in yet today.</p>
      ) : (
        <ul className="hj-ov-rows">
          {recent.map((r) => (
            <li key={r.employeeId}>
              <PersonAvatar name={r.name} size={32} />
              <div className="hj-ov-rows-who">
                {canOpen(`/employees/${r.employeeId}`) ? (
                  <Anchor component={Link} to={`/employees/${r.employeeId}`} c="inherit" className="hj-ov-rows-name">
                    {r.name}
                  </Anchor>
                ) : (
                  <span className="hj-ov-rows-name">{r.name}</span>
                )}
                <span>
                  <StatusBadge
                    status={liveStatus(r.status, { date: today, today, lastOut: r.lastOut, firstIn: r.at }) ?? 'NotComputed'}
                    late={r.lateMin}
                    remote={r.remote}
                  />
                </span>
              </div>
              <span className="hj-ov-rows-time">{fmtTime(r.at)}</span>
            </li>
          ))}
        </ul>
      )}
    </Tile>
  );
}

/** The last pay run: its month, the net pay, its status and how many payslips; or how to start one. */
export function PayrollTile({ run, canOpenPayroll, span }) {
  const link = (label) =>
    canOpenPayroll ? (
      <Anchor component={Link} to="/payroll" size="sm" fw={500} style={{ display: 'inline-flex', alignItems: 'center', gap: 2 }}>
        {label} <IconArrowUpRight size={14} aria-hidden />
      </Anchor>
    ) : null;
  return (
    <Tile span={span} className="hj-ov-pay">
      <TileHead title="Payroll" subtitle={run ? `${bsMonthLabel(run.bs_year, run.bs_month)} run, net pay` : undefined} />
      {run ? (
        <>
          <div className="hj-ov-money" style={{ '--ov-chars': fmtMoney(run.net).length }}>
            {fmtMoney(run.net)}
          </div>
          <div className="hj-ov-meta">
            <StatusBadge status={run.status} />
            <span>{plural(run.headcount, 'payslip')}</span>
          </div>
          <div className="hj-ov-foot">{link('Open pay runs')}</div>
        </>
      ) : canOpenPayroll ? (
        <>
          <p className="hj-ov-empty">No pay run yet. Start one when the month's attendance is final.</p>
          <div className="hj-ov-foot">{link('Go to pay runs')}</div>
        </>
      ) : (
        <p className="hj-ov-empty">No pay run to show.</p>
      )}
    </Tile>
  );
}
