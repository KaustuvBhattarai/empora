import { Anchor, Avatar, Button, Grid, Group, Paper, Skeleton, Stack, Text, ThemeIcon } from '@mantine/core';
import {
  IconAlertTriangle,
  IconArrowUpRight,
  IconCash,
  IconCircleCheck,
  IconClockHour4,
  IconFingerprint,
  IconInbox,
  IconUsersGroup,
} from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { dashboard as dashApi } from '../../api';
import { ArrivalsRibbon } from '../../components/ArrivalsRibbon';
import { ErrorState } from '../../components/feedback';
import { StatStrip, TrendBars } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { liveStatus, StatusBadge } from '../../components/StatusBadge';
import { useAuth } from '../../auth/AuthProvider';
import { attentionTarget } from '../../lib/attention';
import { adToBs, bsMonthBounds } from '../../lib/bs-calendar';
import { bsMonthLabel, fmtDateLong, fmtMoney, fmtTime, greeting, minutesToHm, plural, todayNpt } from '../../lib/format';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { withFilters } from '../../lib/useUrlFilters';

// Icons for the "Needs attention" kinds; where each one is dealt with is lib/attention.js.
const ATTENTION_ICON = {
  device_offline: IconFingerprint,
  unmapped_punches: IconFingerprint,
  ot_unapproved: IconClockHour4,
  leave_overdue: IconInbox,
};

/** The first day of the BS month `today` falls in (the payroll month the exceptions count covers). */
function bsMonthStart(today) {
  try {
    const bs = adToBs(today);
    return bsMonthBounds(bs.year, bs.month).startAd;
  } catch {
    return today;
  }
}

function initials(name) {
  return (name ?? '')
    .split(' ')
    .map((p) => p[0])
    .slice(0, 2)
    .join('');
}

/** Overview for HR and executives: today's attendance, what needs attention, the month's trend and the last pay run. */
export default function DashboardPage() {
  const { user } = useAuth();
  // Executives see this page too: only link to pages the person can open (audit 03 NAV-5).
  const canOpen = useCanOpen();
  const today = todayNpt();
  const q = useQuery(() => dashApi.executive(), []);
  const d = q.data;
  const tile = (k) => d?.tiles.find((t) => t.key === k)?.value ?? 0;
  const arrivals = d?.arrivals ?? { shifts: [], marks: [], notIn: 0 };
  const recent = [...arrivals.marks].reverse().slice(0, 6);
  const firstName = (user?.name ?? '').split(/\s+/)[0];
  const team = canOpen('/attendance');
  const link = (path) => (canOpen(path) ? path : undefined);
  // A count opens its records only when there are some; a zero has nothing behind it and stays static.
  const opens = (n, path) => (Number(n) > 0 && path ? path : undefined);

  return (
    <Stack gap="lg">
      <PageHeader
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

      {q.error && !d ? (
        <ErrorState error={q.error} title="The overview could not be loaded" onRetry={() => void q.reload()} />
      ) : d ? (
        <StatStrip
          label="Today"
          stats={[
            {
              key: 'present',
              label: 'In today',
              value: tile('present'),
              hint: `of ${tile('headcount')} active employees`,
              help: 'People whose day counts as present: at work, working from home, on a half day, or in and not yet out.',
              to: opens(tile('present'), team && withFilters('/attendance', { filter: 'in' })),
            },
            {
              key: 'late',
              label: 'Late',
              value: tile('late'),
              hint: 'after their shift start and grace',
              help: 'People who clocked in today after their own shift start plus its grace minutes.',
              ...(Number(tile('late')) > 0 ? { tone: 'warn' } : {}),
              to: opens(tile('late'), team && withFilters('/attendance', { filter: 'late' })),
            },
            {
              key: 'absent',
              label: 'Absent',
              value: tile('absent'),
              hint: `${arrivals.notIn} not clocked in yet`,
              help: 'People whose day today is marked absent. Someone not in yet is counted only once their day is worked out.',
              to: opens(tile('absent'), team && withFilters('/attendance', { filter: 'absent' })),
            },
            {
              key: 'approvals',
              label: 'Waiting for you',
              value: d.approvalsForYou ?? 0,
              hint: `${tile('pendingApprovals')} pending in the company`,
              help: 'Requests you can approve or reject now. The note counts every pending request, including those waiting on others.',
              to: opens(d.approvalsForYou, '/approvals'),
            },
            {
              key: 'exceptions',
              label: 'Open exceptions',
              value: tile('exceptions'),
              hint: 'this payroll month',
              help: 'Days this BS month, not yet locked, that are incomplete, absent, or have overtime without approval or over the cap.',
              to: opens(
                tile('exceptions'),
                link('/attendance/exceptions') && withFilters('/attendance/exceptions', { from: bsMonthStart(today), to: today }),
              ),
            },
          ]}
        />
      ) : (
        <Skeleton h={98} radius="lg" />
      )}

      <Paper withBorder p="lg">
        <Group justify="space-between" mb="md" align="flex-start" wrap="wrap">
          <div>
            <Text fw={600} size="sm">
              Arrivals today
            </Text>
            <Text size="xs" c="dimmed">
              Each mark is one person's first clock-in, on the shift they work today.
            </Text>
          </div>
          {team ? (
            <Anchor component={Link} to="/attendance" size="sm">
              Open the list
            </Anchor>
          ) : null}
        </Group>
        {!d ? <Skeleton h={90} /> : <ArrivalsRibbon shifts={arrivals.shifts} marks={arrivals.marks} />}
      </Paper>

      <Grid gap="lg">
        <Grid.Col span={{ base: 12, md: 8 }}>
          {d ? (
            <TrendBars
              label="Attendance rate"
              points={d.trend.filter((p) => p.date !== today).map((p) => ({ date: p.date, value: p.presentPct }))}
              hrefFor={team ? (p) => withFilters('/attendance', { date: p.date }) : undefined}
              linkHint="Open that day's attendance"
            />
          ) : (
            <Skeleton h={232} radius="lg" />
          )}
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 4 }}>
          <Paper withBorder p="lg" h="100%">
            <Text fw={600} size="sm" mb="md">
              Needs attention
            </Text>
            {d && d.needsAttention.length === 0 ? (
              <Group gap="sm" wrap="nowrap">
                <ThemeIcon variant="light" color="brand" radius="xl">
                  <IconCircleCheck size={16} />
                </ThemeIcon>
                <Text size="sm" c="dimmed">
                  All clear. Nothing needs attention.
                </Text>
              </Group>
            ) : null}
            <Stack gap="sm">
              {(d?.needsAttention ?? []).map((n, i) => {
                const a = attentionTarget(n.kind);
                const Ico = ATTENTION_ICON[n.kind] ?? IconAlertTriangle;
                return (
                  <Group key={`${n.kind}-${i}`} gap="sm" wrap="nowrap" align="flex-start">
                    <ThemeIcon variant="light" color="orange" radius="md" size={30}>
                      <Ico size={16} stroke={1.7} />
                    </ThemeIcon>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <Text size="sm" lh={1.35} style={{ overflowWrap: 'anywhere' }}>
                        {n.label}
                      </Text>
                      {a && canOpen(a.to) ? (
                        <Anchor component={Link} to={a.to} size="xs">
                          {a.action}
                        </Anchor>
                      ) : null}
                    </div>
                  </Group>
                );
              })}
            </Stack>
          </Paper>
        </Grid.Col>
      </Grid>

      <Grid gap="lg">
        <Grid.Col span={{ base: 12, md: 8 }}>
          <Paper withBorder p="lg" h="100%">
            <Group justify="space-between" mb="sm">
              <Text fw={600} size="sm">
                Latest clock-ins
              </Text>
              <Text size="xs" c="dimmed">
                {plural(arrivals.marks.length, 'clock-in')} so far today
              </Text>
            </Group>
            {!d ? (
              <Skeleton h={120} />
            ) : recent.length === 0 ? (
              <Text size="sm" c="dimmed">
                No one has clocked in yet today.
              </Text>
            ) : (
              <Stack gap={0}>
                {recent.map((r) => (
                  <Group
                    key={r.employeeId}
                    justify="space-between"
                    py={8}
                    wrap="nowrap"
                    style={{ borderTop: '1px solid var(--hj-line-soft)' }}
                  >
                    <Group gap="sm" wrap="nowrap" style={{ minWidth: 0 }}>
                      <Avatar size={28} radius="xl" color="brand" variant="light">
                        {initials(r.name)}
                      </Avatar>
                      {canOpen(`/employees/${r.employeeId}`) ? (
                        <Anchor
                          component={Link}
                          to={`/employees/${r.employeeId}`}
                          c="inherit"
                          size="sm"
                          fw={500}
                          style={{ overflowWrap: 'anywhere' }}
                        >
                          {r.name}
                        </Anchor>
                      ) : (
                        <Text size="sm" fw={500} style={{ overflowWrap: 'anywhere' }}>
                          {r.name}
                        </Text>
                      )}
                    </Group>
                    <Group gap="md" wrap="nowrap">
                      <StatusBadge
                        status={liveStatus(r.status, { date: today, today, lastOut: r.lastOut, firstIn: r.at }) ?? 'NotComputed'}
                        late={r.lateMin}
                        remote={r.remote}
                      />
                      <Text size="sm" className="num" w={44} ta="right">
                        {fmtTime(r.at)}
                      </Text>
                    </Group>
                  </Group>
                ))}
              </Stack>
            )}
          </Paper>
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 4 }}>
          <Paper withBorder p="lg" h="100%">
            <Group justify="space-between" mb="md">
              <Text fw={600} size="sm">
                Payroll
              </Text>
              <ThemeIcon variant="light" color="gray" radius="md" size={28}>
                <IconCash size={16} stroke={1.7} />
              </ThemeIcon>
            </Group>
            {d?.lastPayrollRun ? (
              <Stack gap={4}>
                <Text size="sm" c="dimmed">
                  {bsMonthLabel(d.lastPayrollRun.bs_year, d.lastPayrollRun.bs_month)} run, net pay
                </Text>
                <Text fz={24} fw={600} className="num" style={{ letterSpacing: '-0.02em' }}>
                  {fmtMoney(d.lastPayrollRun.net)}
                </Text>
                <Group gap="xs">
                  <StatusBadge status={d.lastPayrollRun.status} />
                  <Text size="xs" c="dimmed">
                    {plural(d.lastPayrollRun.headcount, 'payslip')}
                  </Text>
                </Group>
                {canOpen('/payroll') ? (
                  <Anchor component={Link} to="/payroll" size="sm" style={{ display: 'inline-flex', alignItems: 'center', gap: 2 }}>
                    Open pay runs <IconArrowUpRight size={14} />
                  </Anchor>
                ) : null}
              </Stack>
            ) : d && !d.lastPayrollRun && canOpen('/payroll') ? (
              <Stack gap="xs">
                <Text size="sm" c="dimmed">
                  No pay run yet. Start one when the month's attendance is final.
                </Text>
                <Anchor component={Link} to="/payroll" size="sm" style={{ display: 'inline-flex', alignItems: 'center', gap: 2 }}>
                  Go to pay runs <IconArrowUpRight size={14} />
                </Anchor>
              </Stack>
            ) : (
              <Text size="sm" c="dimmed">
                No pay run to show.
              </Text>
            )}
            <Text size="xs" c="dimmed" mt="lg">
              Overtime detected this month
            </Text>
            {d && canOpen('/attendance/overtime') ? (
              <Anchor component={Link} to="/attendance/overtime" fw={600} className="num" c="inherit">
                {minutesToHm(d.otMinutesThisMonth)}
              </Anchor>
            ) : (
              <Text fw={600} className="num">
                {d ? minutesToHm(d.otMinutesThisMonth) : '—'}
              </Text>
            )}
          </Paper>
        </Grid.Col>
      </Grid>
    </Stack>
  );
}
