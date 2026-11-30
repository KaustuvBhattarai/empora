import { Anchor, CloseButton, Grid, Group, SegmentedControl, Select, Stack, Text } from '@mantine/core';
import { IconChartHistogram, IconInfoCircle } from '@tabler/icons-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { insights as api } from '../../api/insights';
import { ChartCard } from '../../components/charts/ChartCard';
import { ColumnChart, Donut, HBars, LineChart } from '../../components/charts/Charts';
import { useVizColors } from '../../components/charts/palette';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, LoadingState } from '../../components/feedback';
import { StatStrip } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { fmtDate, fmtMoney, plural, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { employeesLink } from '../people/drilldown';
import { PayAnalytics } from './PayAnalytics';
import { adToBs } from '@/lib/bs-calendar';
import { leaverClasses, splitText } from './attrition';

function rangeOf(months) {
  const now = adToBs(todayNpt());
  let y = now.year;
  let m = now.month;
  const to = `${y}-${String(m).padStart(2, '0')}`;
  for (let i = 1; i < months; i++) {
    m -= 1;
    if (m === 0) {
      m = 12;
      y -= 1;
    }
  }
  return { from: `${y}-${String(m).padStart(2, '0')}`, to };
}

const unitText = (v, unit) => {
  if (v === null) return '—';
  if (unit === 'NPR') return fmtMoney(v, { decimals: 0 });
  if (unit === '%') return `${v}%`;
  if (unit === 'h') return `${v} h`;
  if (unit === 'days') return `${v} d`;
  return v.toLocaleString('en-US');
};

/** The chart that explains each headline number (a click on the number brings it into view). */
const CHART_OF = {
  headcount: 'headcount',
  joins: 'moves',
  exits: 'moves',
  attrition: 'attrition',
  cost: 'cost',
  absenteeism: 'absence',
  late: 'absence',
  hours: 'hours',
  leave: 'leave',
};

/** One-line definitions of the headline numbers (`m` is the last month of the range). */
const HELP = {
  headcount: (m) => `People on the books at the end of ${m}: joined by then and not yet left.`,
  joins: (m) => `People whose join date falls in ${m}.`,
  exits: (m) => `People whose exit date falls in ${m}.`,
  attrition: () => 'Leavers as a share of average headcount, averaged over the months shown and multiplied by 12.',
  cost: () => 'Gross pay plus employer SSF, PF and gratuity in the latest month with a locked pay run.',
  absenteeism: (m) => `Absent days as a share of scheduled working days in ${m}.`,
  late: (m) => `Days that started late as a share of days worked in ${m}.`,
  hours: (m) => `Average hours worked in ${m}, on days with time recorded.`,
  leave: (m) => `Leave days taken in ${m}, all leave types.`,
};

/**
 * The headline numbers. Headcount, Joined and Left open the employee list filtered to exactly those people when the
 * viewer can open it (`list`), and People cost the payroll reports (`payrollReports`); every other number, and those
 * for everyone else, brings its chart into view.
 */
function kpiStats(d, { list, payrollReports, focus }) {
  const last = d.months[d.months.length - 1];
  const prevLabel = d.months.length > 1 ? d.months[d.months.length - 2].label.split(' ')[0] : null;
  const people = {
    headcount: { activeOn: last.endAd },
    joins: { joinedFrom: last.startAd, joinedTo: last.endAd },
    exits: { exitedFrom: last.startAd, exitedTo: last.endAd },
  };
  return d.kpis.map((k) => {
    const delta = k.delta;
    const tone =
      delta === null || delta === 0 || k.goodWhen === 'neutral' ? undefined : (k.goodWhen === 'down') === delta < 0 ? 'ok' : 'warn';
    const vs = k.vs ?? prevLabel;
    const hint =
      delta === null || !vs
        ? undefined
        : `${delta > 0 ? '+' : delta < 0 ? '−' : '±'}${k.unit === '%' ? `${Math.abs(delta)} pts` : unitText(Math.abs(delta), k.unit === 'NPR' ? 'NPR' : k.unit === 'h' ? 'h' : '')} vs ${vs}`;
    const to = list && people[k.key] ? list(people[k.key]) : k.key === 'cost' && payrollReports ? '/payroll/reports' : null;
    const chart = CHART_OF[k.key];
    // No figure, or none of it: nothing behind the number to open, so it stays static.
    const none = k.value === null || k.value === undefined || Number(k.value) === 0;
    return {
      key: k.key,
      label: k.label,
      value: unitText(k.value, k.unit),
      ...(hint ? { hint } : {}),
      ...(tone ? { tone } : {}),
      ...(HELP[k.key] ? { help: HELP[k.key](last.label) } : {}),
      ...(none ? {} : to ? { to } : chart ? { onClick: () => focus(chart) } : {}),
    };
  });
}

/** Workforce insights for HR: trends by Bikram Sambat month, filtered by branch and department, every chart downloadable. */
export default function InsightsPage() {
  const c = useVizColors();
  const nav = useNavigate();
  const canOpen = useCanOpen();
  const [f, setF] = useUrlFilters({ range: '12', branchId: '', orgUnitId: '' });
  const range = ['6', '12', '24'].includes(f.range) ? f.range : '12';
  const filters = useQuery(() => api.filters(), []);
  const q = useMemo(
    () => ({ ...rangeOf(Number(range)), branchId: f.branchId || null, orgUnitId: f.orgUnitId || null }),
    [range, f.branchId, f.orgUnitId],
  );
  const data = useQuery(() => api.get(q), [q]);
  const d = data.data;
  const dl = (ds) => () => {
    api.exportCsv(ds, q).catch((e) => toast.err(e, 'Download failed'));
  };
  const labels = d?.months.map((m) => m.short) ?? [];
  const money = (n) => fmtMoney(n, { decimals: 0 });
  const noCost = d ? d.cost.every((x) => !x.locked) : true;
  // Voluntary and involuntary leavers, plus other and not recorded when there are any (RP-8); null when nobody left.
  const split = d?.attrition.split;
  const classes = leaverClasses(split);
  // Pay for executives (SEC-A-20): none where the company hides it from them, else nothing about fewer than five people.
  const payHidden = d?.pay === 'hidden';
  const payNote = d?.pay === 'grouped' ? '. Months and departments with fewer than five people paid are not shown' : '';
  const hiddenPay = <EmptyState compact title="Pay figures are hidden" hint="This company does not show pay figures to executives." />;

  // Drill-downs into the employee list (HR and the admins who may open it), keeping this page's branch and department.
  const placement = { branchId: f.branchId, orgUnitId: f.orgUnitId };
  const list = canOpen('/employees') ? (extra) => employeesLink({ ...placement, ...extra }) : null;
  const [movesMonth, setMovesMonth] = useState(null);
  useEffect(() => setMovesMonth(null), [q]);

  // A number that has no list brings the chart that explains it into view, outlined for a moment.
  const [focused, setFocused] = useState(null);
  const timer = useRef(0);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const focus = (id) => {
    setFocused(id);
    const reduce = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    document.getElementById(`insights-${id}`)?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'center' });
    document.getElementById(`insights-${id}-title`)?.focus({ preventScroll: true });
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setFocused(null), 2400);
  };
  // The cards sit right under the page title, so their titles are second-level headings (UX-013).
  const card = (id) => ({ id: `insights-${id}`, highlight: focused === id, order: 2 });
  const sel = movesMonth !== null && d?.months[movesMonth] ? { m: d.months[movesMonth], h: d.headcount[movesMonth] } : null;

  return (
    <>
      <PageHeader
        title="Insights"
        subtitle="How the workforce is changing, month by month. Numbers come from employee records, attendance, leave and locked pay runs."
        actions={
          <>
            <Select
              size="sm"
              w={{ base: '100%', xs: 170 }}
              placeholder="All branches"
              clearable
              value={f.branchId || null}
              onChange={(v) => setF({ branchId: v ?? '' })}
              aria-label="Branch"
              data={(filters.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name }))}
            />
            <Select
              size="sm"
              w={{ base: '100%', xs: 190 }}
              placeholder="All departments"
              clearable
              searchable
              value={f.orgUnitId || null}
              onChange={(v) => setF({ orgUnitId: v ?? '' })}
              aria-label="Department"
              data={(filters.data?.orgUnits ?? []).map((o) => ({ value: o.id, label: o.name }))}
            />
            <SegmentedControl
              size="sm"
              value={range}
              onChange={(v) => setF({ range: v })}
              aria-label="Months shown"
              data={[
                { value: '6', label: '6 months' },
                { value: '12', label: '12 months' },
                { value: '24', label: '24 months' },
              ]}
            />
          </>
        }
      />
      {data.error ? <ErrorState error={data.error} title="Could not load the insights" onRetry={() => void data.reload()} /> : null}
      {!d ? (
        data.loading ? (
          <LoadingState label="Loading insights" lines={5} height={88} />
        ) : data.error ? null : (
          <EmptyState
            icon={<IconChartHistogram size={20} stroke={1.6} />}
            title="No insights yet"
            hint="Add employees and run attendance to see trends here."
          />
        )
      ) : (
        <Stack gap="lg" aria-busy={data.loading || undefined}>
          <Text size="xs" c="dimmed" mt={-12}>
            {d.months[0].label} to {d.months[d.months.length - 1].label} · people counts as of {fmtDate(d.asOf)} · changes compare the last
            month with the one before
          </Text>
          <StatStrip stats={kpiStats(d, { list, payrollReports: canOpen('/payroll/reports'), focus })} label="Headline numbers" />

          <Grid gap="lg">
            <Grid.Col span={{ base: 12, md: 6 }}>
              <ChartCard
                {...card('headcount')}
                title="Headcount"
                subtitle={
                  list
                    ? 'People on the books at the end of each month. Select a month to list them.'
                    : 'People on the books at the end of each month'
                }
                onDownload={dl('headcount')}
                table={{
                  columns: ['Month', 'Headcount', 'Joined', 'Left'],
                  rows: d.headcount.map((h) => [h.label, h.headcount, h.joins, h.exits]),
                }}
              >
                <ColumnChart
                  ariaLabel="Headcount by month"
                  labels={labels}
                  series={[{ key: 'hc', label: 'Headcount', values: d.headcount.map((h) => h.headcount) }]}
                  {...(list
                    ? {
                        onColumnClick: (i) => nav(list({ activeOn: d.months[i].endAd })),
                        columnLabel: (i) => `${d.months[i].label}: ${plural(d.headcount[i].headcount, 'person', 'people')}. Open the list`,
                      }
                    : {})}
                />
              </ChartCard>
            </Grid.Col>
            <Grid.Col span={{ base: 12, md: 6 }}>
              <ChartCard
                {...card('moves')}
                title="Joiners and leavers"
                subtitle={`${d.headcount.reduce((s, h) => s + h.joins, 0)} joined, ${d.attrition.exits} left in this period${list ? '. Select a month to list them.' : ''}`}
                footer={
                  list && sel ? (
                    <Group gap="sm" mt="sm" wrap="wrap" aria-live="polite">
                      <Text size="sm" fw={600}>
                        {sel.m.label}:
                      </Text>
                      {sel.h.joins ? (
                        <Anchor component={Link} size="sm" to={list({ joinedFrom: sel.m.startAd, joinedTo: sel.m.endAd })}>
                          {plural(sel.h.joins, 'person', 'people')} joined
                        </Anchor>
                      ) : (
                        <Text size="sm" c="dimmed">
                          nobody joined
                        </Text>
                      )}
                      {sel.h.exits ? (
                        <Anchor component={Link} size="sm" to={list({ exitedFrom: sel.m.startAd, exitedTo: sel.m.endAd })}>
                          {plural(sel.h.exits, 'person', 'people')} left
                        </Anchor>
                      ) : (
                        <Text size="sm" c="dimmed">
                          nobody left
                        </Text>
                      )}
                      <CloseButton size="sm" ml="auto" aria-label="Clear the selected month" onClick={() => setMovesMonth(null)} />
                    </Group>
                  ) : null
                }
                onDownload={dl('headcount')}
                legend={[
                  { label: 'Joined', color: c.series[0] },
                  { label: 'Left', color: c.series[1] },
                ]}
                table={{ columns: ['Month', 'Joined', 'Left', 'Net'], rows: d.headcount.map((h) => [h.label, h.joins, h.exits, h.net]) }}
              >
                <ColumnChart
                  ariaLabel="Joiners and leavers by month"
                  labels={labels}
                  series={[
                    { key: 'j', label: 'Joined', values: d.headcount.map((h) => h.joins), color: c.series[0] },
                    { key: 'x', label: 'Left', values: d.headcount.map((h) => h.exits), color: c.series[1] },
                  ]}
                  {...(list
                    ? {
                        selected: movesMonth,
                        onColumnClick: (i) => setMovesMonth(i === movesMonth ? null : i),
                        columnLabel: (i) =>
                          `${d.months[i].label}: ${d.headcount[i].joins} joined, ${d.headcount[i].exits} left. Show the lists`,
                      }
                    : {})}
                />
              </ChartCard>
            </Grid.Col>
            <Grid.Col span={{ base: 12, md: 6 }}>
              <ChartCard
                {...card('attrition')}
                title="Attrition"
                onDownload={dl('headcount')}
                subtitle={`${d.attrition.monthlyAvgPct}% a month on average, ${d.attrition.annualisedPct}% a year${split ? ` · ${splitText(split)}` : ''}`}
                table={{
                  columns: ['Month', 'Attrition %', 'Left', ...classes.map((k) => k.label)],
                  rows: d.headcount.map((h) => [h.label, h.attritionPct, h.exits, ...classes.map((k) => h[k.key])]),
                }}
              >
                <LineChart
                  ariaLabel="Monthly attrition rate"
                  labels={labels}
                  suffix="%"
                  series={[{ key: 'a', label: 'Attrition', values: d.headcount.map((h) => h.attritionPct) }]}
                />
                {classes.length ? (
                  <ColumnChart
                    ariaLabel="Leavers by month, voluntary and involuntary"
                    labels={labels}
                    height={140}
                    stacked
                    series={classes.map((k, i) => ({
                      key: k.key,
                      label: k.label,
                      values: d.headcount.map((h) => h[k.key]),
                      color: c.series[i],
                    }))}
                  />
                ) : null}
                {!d.exitReasonsAvailable ? (
                  <Text size="xs" c="dimmed" mt={6}>
                    Record exit reasons to see voluntary and involuntary leavers separately.
                  </Text>
                ) : null}
              </ChartCard>
            </Grid.Col>
            <Grid.Col span={{ base: 12, md: 6 }}>
              <ChartCard
                {...card('cost')}
                title="People cost"
                subtitle={`Gross pay plus employer SSF, PF and gratuity, from locked pay runs${payNote}`}
                {...(payHidden ? {} : { onDownload: dl('cost') })}
                legend={[
                  { label: 'Gross pay', color: c.series[0] },
                  { label: 'Employer contributions', color: c.series[1] },
                ]}
                table={{
                  columns: ['Month', 'Gross', 'Employer', 'Total', 'People paid'],
                  rows: d.cost.map((x) => [x.label, x.gross, x.employerContributions, x.totalCost, x.people]),
                }}
                empty={
                  payHidden ? (
                    hiddenPay
                  ) : noCost ? (
                    <EmptyState
                      compact
                      title="No locked pay runs in this period"
                      hint="Costs appear once a pay run is approved and locked."
                    />
                  ) : undefined
                }
              >
                <ColumnChart
                  ariaLabel="People cost by month"
                  labels={labels}
                  stacked
                  money
                  format={money}
                  series={[
                    { key: 'g', label: 'Gross pay', values: d.cost.map((x) => x.gross), color: c.series[0] },
                    { key: 'e', label: 'Employer contributions', values: d.cost.map((x) => x.employerContributions), color: c.series[1] },
                  ]}
                />
              </ChartCard>
            </Grid.Col>
            <Grid.Col span={{ base: 12, md: 6 }}>
              <ChartCard
                {...card('absence')}
                title="Absenteeism and late arrivals"
                subtitle="Share of working days absent, and of days worked that started late"
                onDownload={dl('attendance')}
                legend={[
                  { label: 'Absent', color: c.status.danger },
                  { label: 'Late', color: c.status.warning },
                ]}
                table={{
                  columns: ['Month', 'Absent %', 'Late %', 'Absent days', 'Late days'],
                  rows: d.attendance.map((a) => [a.label, a.absenteeismPct, a.latePct, a.absentDays, a.lateDays]),
                }}
              >
                <LineChart
                  ariaLabel="Absenteeism and late arrival rates"
                  labels={labels}
                  suffix="%"
                  series={[
                    { key: 'abs', label: 'Absent', values: d.attendance.map((a) => a.absenteeismPct), color: c.status.danger },
                    { key: 'late', label: 'Late', values: d.attendance.map((a) => a.latePct), color: c.status.warning },
                  ]}
                />
              </ChartCard>
            </Grid.Col>
            <Grid.Col span={{ base: 12, md: 6 }}>
              <ChartCard
                {...card('hours')}
                title="Average working day"
                subtitle="Hours worked on days with time recorded"
                onDownload={dl('attendance')}
                table={{
                  columns: ['Month', 'Average hours', 'Days worked'],
                  rows: d.attendance.map((a) => [a.label, a.avgWorkedHours, a.presentDays]),
                }}
              >
                <LineChart
                  ariaLabel="Average hours worked per day"
                  labels={labels}
                  suffix=" h"
                  series={[{ key: 'h', label: 'Average hours', values: d.attendance.map((a) => a.avgWorkedHours) }]}
                />
              </ChartCard>
            </Grid.Col>
            <Grid.Col span={{ base: 12, md: 6 }}>
              <ChartCard
                title="Overtime"
                subtitle="Hours detected by attendance, and hours approved for pay"
                onDownload={dl('overtime')}
                legend={[
                  { label: 'Detected', color: c.series[1] },
                  { label: 'Approved', color: c.series[0] },
                ]}
                table={{
                  columns: ['Month', 'Detected (h)', 'Approved (h)'],
                  rows: d.overtime.map((o) => [o.label, o.detectedHours, o.approvedHours]),
                }}
              >
                <ColumnChart
                  ariaLabel="Overtime hours by month"
                  labels={labels}
                  format={(n) => `${n} h`}
                  series={[
                    { key: 'd', label: 'Detected', values: d.overtime.map((o) => o.detectedHours), color: c.series[1] },
                    { key: 'a', label: 'Approved', values: d.overtime.map((o) => o.approvedHours), color: c.series[0] },
                  ]}
                />
              </ChartCard>
            </Grid.Col>
            <Grid.Col span={{ base: 12, md: 6 }}>
              <ChartCard
                {...card('leave')}
                title="Leave taken by type"
                subtitle={`Days taken in this period · ${d.leaveMonthly.reduce((s, m) => s + m.days, 0)} days in total`}
                onDownload={dl('leave')}
                table={{ columns: ['Leave type', 'Days', 'Per employee'], rows: d.leave.map((l) => [l.type, l.days, l.perEmployee]) }}
                empty={d.leave.length ? undefined : <EmptyState compact title="No leave taken in this period" />}
              >
                <HBars data={d.leave.map((l) => ({ label: l.type, value: l.days }))} format={(n) => `${n} d`} />
              </ChartCard>
            </Grid.Col>
          </Grid>

          {d.payAnalytics ? <PayAnalytics pa={d.payAnalytics} q={q} /> : null}

          <SectionTitle hint={`As of ${fmtDate(d.asOf)}${list ? '. Select a department or branch to list its people.' : ''}`}>
            Who works here
          </SectionTitle>
          <Grid gap="lg">
            <Grid.Col span={{ base: 12, sm: 6, lg: 4 }}>
              <ChartCard
                title="Gender"
                onDownload={dl('gender')}
                table={{ columns: ['Gender', 'People'], rows: d.gender.map((g) => [g.label, g.count]) }}
              >
                <Donut ariaLabel="Employees by gender" centerLabel="people" data={d.gender} size={140} />
              </ChartCard>
            </Grid.Col>
            <Grid.Col span={{ base: 12, sm: 6, lg: 4 }}>
              <ChartCard
                title="Tenure"
                subtitle="Years with the company"
                onDownload={dl('tenure')}
                table={{ columns: ['Tenure', 'People'], rows: d.tenure.map((t) => [t.label, t.count]) }}
              >
                <HBars data={d.tenure.map((t) => ({ label: t.label, value: t.count }))} />
              </ChartCard>
            </Grid.Col>
            <Grid.Col span={{ base: 12, sm: 6, lg: 4 }}>
              <ChartCard
                title="Age"
                onDownload={dl('age')}
                table={{ columns: ['Age', 'People'], rows: d.age.map((a) => [a.label, a.count]) }}
              >
                <HBars data={d.age.map((a) => ({ label: a.label, value: a.count }))} />
              </ChartCard>
            </Grid.Col>
            <Grid.Col span={{ base: 12, sm: 6, lg: 4 }}>
              <ChartCard
                title="Departments"
                onDownload={dl('departments')}
                table={{ columns: ['Department', 'People'], rows: d.departments.map((x) => [x.label, x.count]) }}
              >
                <HBars
                  data={d.departments.map((x) => ({
                    label: x.label,
                    value: x.count,
                    ...(list && x.id ? { to: list({ activeOn: d.asOf, orgUnitId: x.id, orgUnitOnly: true }) } : {}),
                  }))}
                  linkHint={(x) => `${x.value === 1 ? 'person' : 'people'}. Open the list`}
                />
              </ChartCard>
            </Grid.Col>
            <Grid.Col span={{ base: 12, sm: 6, lg: 4 }}>
              <ChartCard
                title="Branches"
                onDownload={dl('branches')}
                table={{ columns: ['Branch', 'People'], rows: d.branches.map((x) => [x.label, x.count]) }}
              >
                <HBars
                  data={d.branches.map((x) => ({
                    label: x.label,
                    value: x.count,
                    ...(list && x.id ? { to: list({ activeOn: d.asOf, branchId: x.id }) } : {}),
                  }))}
                  linkHint={(x) => `${x.value === 1 ? 'person' : 'people'}. Open the list`}
                />
              </ChartCard>
            </Grid.Col>
            <Grid.Col span={{ base: 12, sm: 6, lg: 4 }}>
              <ChartCard
                title="People cost by department"
                subtitle={`Whole period, locked pay runs${payNote}`}
                {...(payHidden ? {} : { onDownload: dl('costByDepartment') })}
                table={{ columns: ['Department', 'Total cost'], rows: d.costByDepartment.map((x) => [x.label, x.totalCost]) }}
                empty={
                  payHidden ? (
                    hiddenPay
                  ) : d.costByDepartment.length ? undefined : (
                    <EmptyState compact title="No locked pay runs in this period" />
                  )
                }
              >
                <HBars data={d.costByDepartment.map((x) => ({ label: x.label, value: x.totalCost }))} format={money} />
              </ChartCard>
            </Grid.Col>
          </Grid>
          <Group gap={6} c="dimmed">
            <IconInfoCircle size={14} stroke={1.6} />
            <Text size="xs">Branch and department filters use where each person sits today. Months follow the Bikram Sambat calendar.</Text>
          </Group>
        </Stack>
      )}
    </>
  );
}
