import { Button, Skeleton } from '@mantine/core';
import { IconCalendarExclamation, IconClockPlus, IconInbox, IconUsersGroup } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { dashboard as dashApi, leave as leaveApi } from '../../api';
import { ErrorState } from '../../components/feedback';
import { Workforce } from '../../components/dashboard/Workforce';
import { AttentionTile, ClearTile } from '../../components/overview/Attention';
import { ArrivalsTile, LatestTile, PayrollTile, RateTile } from '../../components/overview/AttendanceTiles';
import { dayParts, pairSpans, rateWeek, rowSpans, workingWeek } from '../../components/overview/figures';
import { StatTile } from '../../components/overview/StatTile';
import { place } from '../../components/overview/Tile';
import { TodayTile } from '../../components/overview/TodayTile';
import { WhosIn } from '../../components/overview/WhosIn';
import { OFF_DAYS, WhosOff } from '../../components/overview/WhosOff';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { useAuth } from '../../auth/AuthProvider';
import { adToBs, bsMonthBounds } from '../../lib/bs-calendar';
import { addDays, fmtDateLong, fmtTime, greeting, minutesToHm, plural, todayNpt } from '../../lib/format';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { withFilters } from '../../lib/useUrlFilters';

/** The first day of the BS month `today` falls in (the payroll month the exceptions count covers). */
function bsMonthStart(today) {
  try {
    const bs = adToBs(today);
    return bsMonthBounds(bs.year, bs.month).startAd;
  } catch {
    return today;
  }
}

const HELP = {
  late: 'People who clocked in today after their own shift start plus its grace minutes.',
  absent: 'People whose day today is marked absent. Someone not in yet is counted only once their day is worked out.',
  approvals: 'Requests you can approve or reject now. The note counts every pending request, including those waiting on others.',
  exceptions: 'Days this BS month, not yet locked, that are incomplete, absent, or have overtime without approval or over the cap.',
};
const WEEK = 'Last 7 working days';
const TODAY_HINT = 'Who is in, who is off and what needs you.';

/** The page while it loads: the same grid, in placeholders, so nothing jumps when the figures arrive. */
function OverviewSkeleton() {
  const block = (span, h) => <Skeleton radius="lg" h={h} style={place(span)} />;
  return (
    <div className="hj-ov" aria-busy="true">
      <section className="hj-ov-section">
        <SectionTitle hint={TODAY_HINT}>Today</SectionTitle>
        <div className="hj-ov-grid">
          {block({ lg: 6, md: 2, rows: 2 }, 420)}
          {block({ lg: 6, md: 2 }, 200)}
          {block({ lg: 6, md: 2 }, 204)}
          {block({ lg: 4, md: 1 }, 168)}
          {block({ lg: 4, md: 1 }, 168)}
          {block({ lg: 4, md: 2 }, 168)}
        </div>
      </section>
    </div>
  );
}

/**
 * Overview for HR and executives, as a calm bento grid: today's attendance as a ring with who is in and who is off
 * beside it, then a tile for each thing that needs attention (or one "All clear"), then the day's arrivals, the
 * month's rate, the latest clock-ins and pay, and the company at a glance (components/dashboard/Workforce).
 */
export default function DashboardPage() {
  const { user } = useAuth();
  // Executives see this page too: only link to pages the person can open (audit 03 NAV-5).
  const canOpen = useCanOpen();
  const today = todayNpt();
  const q = useQuery(() => dashApi.executive(), []);
  const off = useQuery(() => leaveApi.teamCalendar(today, addDays(today, OFF_DAYS - 1)), [today]);
  const d = q.data;
  const [asOf, setAsOf] = useState(null);
  useEffect(() => {
    if (d) setAsOf(fmtTime(new Date()));
  }, [d]);
  // Shift Schedule › Dashboard opens this page at its per-shift arrivals (/overview#arrivals), once they are drawn.
  const { hash } = useLocation();
  useEffect(() => {
    if (!d || !hash) return;
    document.getElementById(hash.slice(1))?.scrollIntoView({ block: 'start' });
  }, [d, hash]);

  const firstName = (user?.name ?? '').split(/\s+/)[0];
  const team = canOpen('/attendance');
  const link = (path) => (canOpen(path.split(/[?#]/)[0]) ? path : undefined);
  // A count opens its records only when there are some; a zero has nothing behind it and stays static.
  const opens = (n, path) => (Number(n) > 0 && path ? path : undefined);
  const who = (filter) => (team ? withFilters('/attendance', { filter }) : undefined);

  const header = (
    <PageHeader
      greeting
      title={`${greeting()}${firstName ? `, ${firstName}` : ''}`}
      subtitle={fmtDateLong(today)}
      actions={
        <>
          {canOpen('/reports') ? (
            <Button variant="default" component={Link} to="/reports">
              Reports
            </Button>
          ) : null}
          {team ? (
            <Button component={Link} to="/attendance" leftSection={<IconUsersGroup size={16} stroke={1.8} />}>
              See who's in
            </Button>
          ) : null}
        </>
      }
    />
  );

  if (!d)
    return (
      <div className="hj-ov-page">
        {header}
        {q.error ? (
          <ErrorState error={q.error} title="The overview could not be loaded" onRetry={() => void q.reload()} />
        ) : (
          <OverviewSkeleton />
        )}
      </div>
    );

  const tile = (key) => Number(d.tiles.find((t) => t.key === key)?.value ?? 0);
  const arrivals = d.arrivals ?? { shifts: [], marks: [], notIn: 0 };
  // The earliest shift start of the day ('HH:MM' sorts as text), for "No one has clocked in yet" before it.
  const firstStart = arrivals.shifts
    .map((s) => s.start)
    .filter(Boolean)
    .sort()[0];
  const parts = dayParts({ tiles: d.tiles, daily: d.daily, today, notIn: arrivals.notIn });
  const late = tile('late');
  const absent = tile('absent');
  const exceptions = tile('exceptions');
  const pending = tile('pendingApprovals');
  const waiting = Number(d.approvalsForYou ?? 0);
  const alerts = d.needsAttention ?? [];
  const othersWait =
    pending > waiting
      ? `${plural(pending - waiting, 'request')} in the company ${pending - waiting === 1 ? 'waits' : 'wait'} on others.`
      : null;

  // What needs attention: a tile for each number above zero; the zeros fold into one calm tile.
  const needs = [];
  const clear = [];
  if (late > 0)
    needs.push((span) => (
      <StatTile
        key="late"
        label="Late"
        value={late}
        dot="var(--hj-warning)"
        hint="after their shift start and grace"
        help={HELP.late}
        to={opens(late, who('late'))}
        trend={workingWeek(d.daily, today, 'late')}
        trendLabel={WEEK}
        span={span}
      />
    ));
  else clear.push({ key: 'late', text: 'No one is late' });
  if (absent > 0)
    needs.push((span) => (
      <StatTile
        key="absent"
        label="Absent"
        value={absent}
        dot="var(--hj-danger)"
        hint={`${plural(arrivals.notIn, 'person', 'people')} not clocked in yet`}
        help={HELP.absent}
        to={opens(absent, who('absent'))}
        trend={workingWeek(d.daily, today, 'absent')}
        trendLabel={WEEK}
        span={span}
      />
    ));
  else clear.push({ key: 'absent', text: 'No one is absent' });
  if (waiting > 0)
    needs.push((span) => (
      <StatTile
        key="approvals"
        label="Waiting for you"
        icon={IconInbox}
        value={waiting}
        hint={`${plural(pending, 'request')} pending in the company`}
        help={HELP.approvals}
        to={opens(waiting, '/approvals')}
        span={span}
      />
    ));
  else clear.push({ key: 'approvals', text: 'Nothing is waiting for you', note: othersWait });
  if (exceptions > 0)
    needs.push((span) => (
      <StatTile
        key="exceptions"
        label="Open exceptions"
        icon={IconCalendarExclamation}
        value={exceptions}
        hint="this payroll month"
        help={HELP.exceptions}
        to={opens(
          exceptions,
          link('/attendance/exceptions') && withFilters('/attendance/exceptions', { from: bsMonthStart(today), to: today }),
        )}
        span={span}
      />
    ));
  else clear.push({ key: 'exceptions', text: 'No open exceptions this payroll month' });
  if (alerts.length) needs.push((span) => <AttentionTile key="alerts" items={alerts} canOpen={canOpen} span={span} />);
  else clear.push({ key: 'alerts', text: 'No alerts from terminals, overtime or leave' });

  // Nothing needs anyone: one calm tile says so. Otherwise what is clear is listed beside what is not, if anything is.
  const row = [...needs];
  if (!needs.length)
    row.push((span) => (
      <ClearTile
        key="clear"
        all
        sentence="No one is late or absent, nothing is waiting for you, no exceptions are open and there are no alerts."
        note={othersWait}
        span={span}
      />
    ));
  else if (clear.length) row.push((span) => <ClearTile key="clear" items={clear} span={span} />);
  const lg = rowSpans(row.length);
  const md = pairSpans(row.length);

  return (
    <div className="hj-ov-page">
      {header}
      <div className="hj-ov">
        <section className="hj-ov-section" aria-labelledby="hj-ov-today">
          <SectionTitle id="hj-ov-today" hint={TODAY_HINT}>
            Today
          </SectionTitle>
          <div className="hj-ov-grid">
            <TodayTile
              parts={parts}
              week={rateWeek(d.trend, today)}
              asOf={asOf}
              links={{ in: who('in'), late: who('late'), absent: who('absent'), leave: who('leave'), notIn: who('notyet') }}
              span={{ lg: 6, md: 2, rows: 2 }}
            />
            <WhosIn marks={arrivals.marks} to={who('in')} firstStart={firstStart} span={{ lg: 6, md: 2 }} />
            <WhosOff
              from={today}
              data={off.data}
              loading={off.loading && !off.data}
              error={off.error}
              to={link('/leave')}
              own={!team}
              span={{ lg: 6, md: 2 }}
            />
            {row.map((make, i) => make({ lg: lg[i], md: md[i] }))}
          </div>
        </section>

        <section className="hj-ov-section" aria-labelledby="hj-ov-attendance">
          <SectionTitle id="hj-ov-attendance" hint="The day's arrivals, the month's rate, the latest clock-ins and pay.">
            Attendance and pay
          </SectionTitle>
          <div className="hj-ov-grid">
            <ArrivalsTile arrivals={arrivals} team={team} span={{ lg: 7, md: 2 }} />
            <LatestTile marks={arrivals.marks} today={today} canOpen={canOpen} span={{ lg: 5, md: 2 }} />
            <RateTile
              points={d.trend.filter((p) => p.date !== today).map((p) => ({ date: p.date, value: p.presentPct }))}
              hrefFor={team ? (p) => withFilters('/attendance', { date: p.date }) : undefined}
              span={{ lg: 7, md: 2, rows: 2 }}
            />
            <PayrollTile run={d.lastPayrollRun} canOpenPayroll={canOpen('/payroll')} span={{ lg: 5, md: 1 }} />
            <StatTile
              label="Overtime detected"
              icon={IconClockPlus}
              value={d.otMinutesThisMonth ?? 0}
              format={(n) => minutesToHm(Math.round(n))}
              hint="this month"
              to={link('/attendance/overtime')}
              span={{ lg: 5, md: 1 }}
            />
          </div>
        </section>

        {d.workforce ? (
          <section className="hj-ov-section" aria-labelledby="hj-ov-org">
            <SectionTitle id="hj-ov-org" hint="Who works here, how they are employed and what waits for a decision.">
              Organisation
            </SectionTitle>
            <div className="hj-ov-stack">
              <Workforce w={d.workforce} canOpen={canOpen} />
            </div>
          </section>
        ) : null}
      </div>
    </div>
  );
}
