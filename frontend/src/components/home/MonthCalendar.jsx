import { Anchor, Paper, Popover, Text, Tooltip } from '@mantine/core';
import { IconChevronRight } from '@tabler/icons-react';
import { useId, useMemo } from 'react';
import { Link } from 'react-router-dom';
import { BS_MONTH_NAMES_EN } from '../../lib/bs-calendar';
import { bsMonthGrid } from '../../lib/bs';
import { bsMonthLabel, fmtDateLong, fmtGregorian, fmtTime, minutesToHm } from '../../lib/format';
import { liveStatus, StatusBadge, statusLabel, toneVar } from '../StatusBadge';
import { CountUp } from '../visual/CountUp';
import { DAY_TONES, dayTone, monthWeeks, parseBsMonth } from './home';
import './home.css';

const WEEKDAYS = [
  ['Sun', 'Sunday'],
  ['Mon', 'Monday'],
  ['Tue', 'Tuesday'],
  ['Wed', 'Wednesday'],
  ['Thu', 'Thursday'],
  ['Fri', 'Friday'],
  ['Sat', 'Saturday'],
];

/**
 * This month on the employee home: the current Nepali (BS) month as a calendar, each day tinted with its status
 * (present, late, absent, on leave, a day off; a missing punch is ringed), today ringed in the accent and the days
 * still to come plain. A day with a record is a button that shows what it held. A key in words sits under the grid,
 * and every day's name says its status, so colour is never the only signal. The month's totals follow as a quiet row.
 *
 * - `month`: the dashboard's month (`{ bs: 'YYYY-MM', from, to }`); without a BS month only the totals show.
 * - `days`: the month's attendance records (GET /attendance/days), or null while they load.
 * - `stats`: `[{ key, label, value, format?, help?, to?, tone? }]`, each figure counted up, a link when it has `to`.
 * - `attendanceLink`: where a day's details continue (My attendance), when the person can open it.
 */
export function MonthCalendar({ month, days, today, stats, attendanceLink }) {
  const titleId = useId();
  const ym = parseBsMonth(month.bs);
  const weeks = useMemo(() => {
    if (!ym) return [];
    try {
      return monthWeeks(bsMonthGrid(ym.year, ym.month));
    } catch {
      return [];
    }
  }, [ym?.year, ym?.month]); // eslint-disable-line react-hooks/exhaustive-deps -- the month, not the object
  const byDate = useMemo(() => new Map((days ?? []).map((d) => [d.local_date, d])), [days]);
  const hasMissing = (days ?? []).some((d) => dayTone(d, today) === 'missing');
  const legend = DAY_TONES.filter((t) => t.tone !== 'missing' || hasMissing);

  return (
    <Paper withBorder component="section" aria-labelledby={titleId} className="hj-home-card hj-home-month">
      <div className="hj-home-head">
        <div>
          <h2 id={titleId} className="hj-home-title">
            This month
          </h2>
          {ym ? <p className="hj-home-sub">{bsMonthLabel(ym.year, ym.month)}</p> : null}
        </div>
        {attendanceLink ? (
          <Anchor component={Link} to={attendanceLink} size="sm">
            View attendance
          </Anchor>
        ) : null}
      </div>

      {weeks.length ? (
        <>
          <table className="hj-home-cal" aria-labelledby={titleId}>
            <thead>
              <tr>
                {WEEKDAYS.map(([short, long]) => (
                  <th key={short} scope="col" abbr={long}>
                    {short}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {weeks.map((week, i) => (
                <tr key={i}>
                  {week.map((cell, j) => (
                    <td key={j}>
                      {cell ? <Day cell={cell} day={byDate.get(cell.ad)} today={today} attendanceLink={attendanceLink} /> : null}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <ul className="hj-home-legend" aria-label="Key to the calendar">
            {legend.map((t) => (
              <li key={t.tone}>
                <span className="hj-home-swatch" data-tone={t.tone} aria-hidden />
                {t.label}
              </li>
            ))}
            <li>
              <span className="hj-home-swatch" data-today="" aria-hidden />
              Today
            </li>
          </ul>
        </>
      ) : null}

      <Totals stats={stats} />
    </Paper>
  );
}

/** One day of the grid: a plain number, or a button with the day's status when it has a record. */
function Day({ cell, day, today, attendanceLink }) {
  const isToday = cell.ad === today;
  const tone = dayTone(day, today);
  const status = day ? liveStatus(day.status, { date: day.local_date, today, lastOut: day.last_out, firstIn: day.first_in }) : null;
  // The number is what shows; the rest of the name completes the date and says the status in words.
  const name = (
    <span className="hj-visually-hidden">
      {` ${BS_MONTH_NAMES_EN[cell.bs.month - 1]}${isToday ? ', today' : ''}${status ? `, ${statusLabel(status).toLowerCase()}` : ''}${
        day?.late_min > 0 ? `, ${day.late_min} min late` : ''
      }`}
    </span>
  );
  if (!day || !tone)
    return (
      <span className="hj-home-day" data-today={isToday ? '' : undefined}>
        {cell.bs.day}
        {name}
      </span>
    );
  return (
    // Focus moves into the popover (to the start of what it says, so it is read from the date on), Escape closes it and
    // focus goes back to the day.
    <Popover position="top" withArrow arrowSize={10} width={240} shadow="md" radius="lg" trapFocus returnFocus>
      <Popover.Target>
        <button type="button" className="hj-home-day" data-tone={tone} data-today={isToday ? '' : undefined}>
          {cell.bs.day}
          {name}
        </button>
      </Popover.Target>
      <Popover.Dropdown>
        <div className="hj-home-daycard" tabIndex={-1} data-autofocus>
          <div>
            <Text size="sm" fw={600}>
              {fmtDateLong(cell.ad)}
            </Text>
            <Text size="xs" c="dimmed">
              {fmtGregorian(cell.ad)}
            </Text>
          </div>
          <div>
            <StatusBadge status={status} late={day.late_min} />
          </div>
          <dl className="hj-home-facts">
            <dt>First in</dt>
            <dd>{fmtTime(day.first_in)}</dd>
            <dt>Last out</dt>
            <dd>{fmtTime(day.last_out)}</dd>
            <dt>Worked</dt>
            <dd>{minutesToHm(day.worked_min ?? 0)}</dd>
            {day.ot_min > 0 ? (
              <>
                <dt>Overtime</dt>
                <dd>{minutesToHm(day.ot_min)}</dd>
              </>
            ) : null}
          </dl>
          {attendanceLink ? (
            <Anchor component={Link} to={attendanceLink} size="sm">
              Open in My attendance
            </Anchor>
          ) : null}
        </div>
      </Popover.Dropdown>
    </Popover>
  );
}

/** The month's totals: a figure over a quiet label, each a link to the days behind it when it has somewhere to go. */
function Totals({ stats }) {
  return (
    <div className="hj-home-totals" role="group" aria-label="Your attendance this month">
      <div className="hj-home-totals-grid">
        {stats.map((s) => (
          <Total key={s.key} stat={s} />
        ))}
      </div>
    </div>
  );
}

function Total({ stat: s }) {
  const body = (
    <>
      <span className="hj-figure hj-home-total-figure">
        <CountUp value={s.value} format={s.format} />
      </span>
      <span className="hj-home-total-label">
        {s.tone ? <span className="hj-dot" style={{ background: toneVar(s.tone) }} aria-hidden /> : null}
        <span>{s.label}</span>
        {s.to ? <IconChevronRight size={14} stroke={1.8} aria-hidden /> : null}
      </span>
      {s.help ? <span className="hj-visually-hidden">{`. ${s.help}`}</span> : null}
    </>
  );
  const cell = s.to ? (
    <Link className="hj-home-total" to={s.to}>
      {body}
    </Link>
  ) : (
    <div className="hj-home-total">{body}</div>
  );
  if (!s.help) return cell;
  return (
    <Tooltip label={s.help} maw={300} position="top-start" openDelay={400}>
      {cell}
    </Tooltip>
  );
}
