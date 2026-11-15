import { Badge, Button, Group, Paper, SimpleGrid, Stack, Switch, Text, ThemeIcon } from '@mantine/core';
import {
  IconAlertTriangle,
  IconCashOff,
  IconDeviceDesktopOff,
  IconFileAlert,
  IconListCheck,
  IconRefresh,
  IconUserCheck,
} from '@tabler/icons-react';
import { useRef, useState } from 'react';
import { group as groupApi } from '../../api/group';
import { useAuth } from '../../auth/AuthProvider';
import { useCompanies } from '../../auth/CompaniesProvider';
import { ChartCard } from '../../components/charts/ChartCard';
import { LineChart } from '../../components/charts/Charts';
import { useVizColors } from '../../components/charts/palette';
import { DataTable } from '../../components/DataTable';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, LoadingState } from '../../components/feedback';
import { SwitchLink } from '../../components/group/SwitchLink';
import { StatStrip } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { attentionByCompany, canOpen as canOpenIn } from '../../lib/group';
import { bsMonthLabel, fmtDate, fmtMoney, minutesToHm } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { withFilters } from '../../lib/useUrlFilters';
import { bsMonthOf } from '../people/drilldown';

const ICON = {
  devices_offline: IconDeviceDesktopOff,
  payroll_not_run: IconCashOff,
  documents_expiring: IconFileAlert,
  probation_due: IconUserCheck,
  approvals: IconListCheck,
};
const TONE_COLOR = { bad: 'red', warn: 'orange', info: 'blue', ok: 'teal' };
const whole = (v) => fmtMoney(v, { decimals: 0 });

/**
 * The headline numbers (audit 03 §4). Companies and People open the group pages that list them when the viewer may
 * open those; the per-company figures (today's attendance, approvals, exceptions, overtime, pay) open the By company
 * table, where each company's number opens that company's own page.
 */
function stats(d, { canOpen, toTable }) {
  const t = d.totals;
  const out = [
    {
      key: 'companies',
      label: 'Companies',
      value: d.companies.length,
      help: 'Companies of the group you can see.',
      ...(canOpen('/group/companies') ? { to: '/group/companies' } : { onClick: toTable }),
    },
    {
      key: 'people',
      label: 'People',
      value: t.headcount,
      hint: `+${t.joiners} joined, ${t.leavers} left this month`,
      help: 'People employed today in these companies: joined by today and not yet left.',
      ...(canOpen('/group/people') ? { to: withFilters('/group/people', { status: 'all', activeOn: d.date }) } : { onClick: toTable }),
    },
    {
      key: 'in',
      label: 'In today',
      value: t.present,
      hint: `${t.late} late, ${t.absent} absent, ${t.onLeave} on leave`,
      help: "People at work today. Each company's figure below opens its attendance.",
      ...(t.present ? { onClick: toTable } : {}),
    },
    {
      key: 'approvals',
      label: 'Waiting for approval',
      value: t.pendingApprovals,
      tone: t.pendingApprovals ? 'warn' : 'ok',
      help: "Requests waiting for a decision in each company. Each company's figure below opens its approvals.",
      ...(t.pendingApprovals ? { onClick: toTable } : {}),
    },
    {
      key: 'exceptions',
      label: 'Open exceptions',
      value: t.exceptions,
      tone: t.exceptions ? 'warn' : 'ok',
      help: 'Days this month, not yet locked, with a missing punch, an absence or overtime without approval.',
      ...(t.exceptions ? { onClick: toTable } : {}),
    },
  ];
  if (t.payrollCost !== null && t.payrollCost !== undefined)
    out.push({
      key: 'cost',
      label: 'Latest payroll cost',
      value: whole(t.payrollCost),
      hint: `Latest locked run of each company${t.payHidden ? ' you may see' : ''}`,
      help: "Gross pay plus employer contributions of each company's latest locked pay run.",
      ...(Number(t.payrollCost) ? { onClick: toTable } : {}),
    });
  else
    out.push({
      key: 'ot',
      label: 'Overtime this month',
      value: minutesToHm(t.otMinutes),
      hint: `${t.otAwaiting} awaiting review`,
      help: 'Overtime recorded this month: approved time where reviewed, detected time otherwise.',
      ...(t.otMinutes ? { onClick: toTable } : {}),
    });
  return out;
}

function AttritionChart({ d }) {
  const c = useVizColors();
  const months = d.attrition ?? [];
  const labels = months.map((m) => m.short);
  const series = [{ key: 'group', label: 'Group', values: months.map((m) => m.attritionPct), color: c.series[0] }];
  if (d.companies.length > 1)
    d.companies.forEach((co, i) =>
      series.push({
        key: co.code,
        label: co.name,
        color: c.series[(i + 1) % c.series.length],
        values: months.map((m) => m.byCompany?.[co.id] ?? null),
      }),
    );
  const empty = !months.some((m) => m.start || m.end);
  return (
    <ChartCard
      title="Attrition, last 12 months"
      subtitle="Leavers as a share of average headcount, per BS month"
      legend={series.map((s) => ({ label: s.label, color: s.color }))}
      table={{ columns: ['Month', 'Leavers', 'Attrition %'], rows: months.map((m) => [m.label, m.exits, m.attritionPct]) }}
      empty={empty ? <EmptyState compact title="No headcount history yet" /> : undefined}
    >
      <LineChart labels={labels} series={series} suffix="%" ariaLabel="Attrition by month" />
    </ChartCard>
  );
}

function NeedsAttention({ items }) {
  const groups = attentionByCompany(items);
  if (!groups.length)
    return (
      <EmptyState
        compact
        title="Nothing needs attention"
        hint="No offline devices, missed payroll, expiring documents or waiting approvals."
      />
    );
  return (
    <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
      {groups.map((g) => (
        <Paper withBorder p="md" key={g.companyId}>
          <Group justify="space-between" mb="xs" wrap="nowrap" align="flex-start">
            <Text fw={600} size="sm" style={{ minWidth: 0, overflowWrap: 'anywhere' }}>
              {g.companyName}
            </Text>
            {g.active ? (
              <Badge size="xs" variant="light">
                You are here
              </Badge>
            ) : (
              <Text size="xs" c="dimmed">
                {g.companyCode}
              </Text>
            )}
          </Group>
          <Stack gap={8}>
            {g.items.map((i) => {
              const Ico = ICON[i.kind] ?? IconAlertTriangle;
              return (
                <Group key={i.kind} justify="space-between" wrap="nowrap" gap="sm">
                  <Group gap={8} wrap="nowrap" style={{ minWidth: 0, flex: 1 }}>
                    <ThemeIcon size={26} radius="md" variant="light" color={TONE_COLOR[i.tone] ?? 'gray'} style={{ flex: 'none' }}>
                      <Ico size={15} stroke={1.7} />
                    </ThemeIcon>
                    <Text size="sm" style={{ minWidth: 0, overflowWrap: 'anywhere' }}>
                      {i.label}
                    </Text>
                  </Group>
                  <SwitchLink
                    companyId={i.companyId}
                    to={i.next}
                    button
                    style={{ flex: 'none' }}
                    aria-label={`Open: ${i.label} (${g.companyName})`}
                  >
                    Open
                  </SwitchLink>
                </Group>
              );
            })}
          </Stack>
        </Paper>
      ))}
    </SimpleGrid>
  );
}

/** The active company's own choice (its admins): hide its pay figures from executives in group views. */
function PayPolicy({ onChange }) {
  const { active } = useCompanies();
  const q = useQuery(() => groupApi.payPolicy(), []);
  const [busy, setBusy] = useState(false);
  if (!q.data) return null;
  return (
    <Paper withBorder p="md">
      <Switch
        label={`Hide the pay figures of ${active?.name ?? 'this company'} from executives`}
        description="Group executives then see its people and attendance but not its payroll cost. HR and payroll admins still see it."
        checked={q.data.hidePayFromExecutives}
        disabled={busy}
        onChange={async (e) => {
          const hide = e.currentTarget.checked;
          setBusy(true);
          try {
            q.setData(await groupApi.setPayPolicy(hide));
            toast.ok(hide ? 'Executives no longer see pay figures of this company.' : 'Executives see pay figures of this company.');
            onChange();
          } catch (ex) {
            toast.err(ex);
          } finally {
            setBusy(false);
          }
        }}
      />
    </Paper>
  );
}

export default function GroupOverviewPage() {
  const { hasRole } = useAuth();
  const { me } = useCompanies();
  const canOpen = useCanOpen();
  const [refresh, setRefresh] = useState(0);
  const q = useQuery(() => groupApi.dashboard(refresh > 0), [refresh]);
  const d = q.data;
  const tableRef = useRef(null);
  const toTable = () => {
    const reduce = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    tableRef.current?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
    document.getElementById('group-by-company')?.focus({ preventScroll: true });
  };
  // A company's figure opens that company's page (switching to it first) when the viewer's roles there open it.
  const rolesIn = (companyId) => me?.companies?.find((c) => c.id === companyId)?.roles ?? null;
  const monthStart = d ? (bsMonthOf(d.date)?.startAd ?? d.date) : null;
  const figure = (c, count, to, what, shown = count) => {
    const roles = rolesIn(c.id);
    if (!count || !roles || !canOpenIn(to, roles)) return <span className="num">{shown}</span>;
    return (
      <SwitchLink companyId={c.id} to={to} className="num" aria-label={`${what} in ${c.name}: ${shown}. Open`}>
        {shown}
      </SwitchLink>
    );
  };
  return (
    <Stack gap="lg">
      <PageHeader
        title="Group overview"
        subtitle={
          d
            ? `Every company of the group you can see, ${fmtDate(d.date)}. Figures refresh every minute.`
            : 'Every company of the group you can see, today.'
        }
        actions={
          <Button
            variant="default"
            size="sm"
            leftSection={<IconRefresh size={16} stroke={1.6} />}
            loading={q.loading && !!d}
            onClick={() => setRefresh((n) => n + 1)}
          >
            Refresh
          </Button>
        }
      />
      {q.error ? <ErrorState error={q.error} title="Could not load the group overview" onRetry={() => setRefresh((n) => n + 1)} /> : null}
      {!d && q.loading ? <LoadingState label="Loading the group overview" lines={4} height={72} /> : null}
      {d ? (
        <>
          <StatStrip stats={stats(d, { canOpen, toTable })} label="Group headline numbers" />
          <div>
            <SectionTitle hint="Each opens in that company: the switcher moves you there first.">Needs attention</SectionTitle>
            <NeedsAttention items={d.needsAttention} />
          </div>
          <div ref={tableRef} style={{ scrollMarginTop: 80 }}>
            <SectionTitle hint={`Today, and ${d.month.label} so far. A company's figure opens its page there.`}>
              <span id="group-by-company" tabIndex={-1} style={{ outline: 'none' }}>
                By company
              </span>
            </SectionTitle>
            <DataTable
              rows={d.companies}
              rowKey={(c) => c.id}
              caption="Figures by company"
              columns={[
                {
                  key: 'name',
                  header: 'Company',
                  sticky: true,
                  render: (c) => (
                    <div style={{ minWidth: 0 }}>
                      <Group gap={6} wrap="wrap" style={{ rowGap: 2 }}>
                        <Text size="sm" fw={500} style={{ overflowWrap: 'anywhere' }}>
                          {c.name}
                        </Text>
                        {c.active ? (
                          <Badge size="xs" variant="light" style={{ flex: 'none' }}>
                            Active
                          </Badge>
                        ) : null}
                      </Group>
                      <Text size="xs" c="dimmed">
                        {c.code}
                      </Text>
                    </div>
                  ),
                },
                {
                  key: 'headcount',
                  header: 'People',
                  align: 'right',
                  render: (c) => (
                    <div>
                      {figure(c, c.headcount, withFilters('/employees', { status: 'all', activeOn: d.date }), 'People')}
                      <Text size="xs" c="dimmed" className="num" title={`${c.joiners} joined and ${c.leavers} left this month`}>
                        <span aria-hidden>
                          +{c.joiners} / −{c.leavers}
                        </span>
                        <span className="hj-visually-hidden">{`${c.joiners} joined and ${c.leavers} left this month`}</span>
                      </Text>
                    </div>
                  ),
                },
                {
                  key: 'present',
                  header: 'In today',
                  align: 'right',
                  render: (c) => figure(c, c.present, '/attendance?filter=in', 'In today'),
                },
                { key: 'late', header: 'Late', align: 'right', render: (c) => figure(c, c.late, '/attendance?filter=late', 'Late today') },
                {
                  key: 'absent',
                  header: 'Absent',
                  align: 'right',
                  render: (c) => figure(c, c.absent, '/attendance?filter=absent', 'Absent today'),
                },
                {
                  key: 'onLeave',
                  header: 'On leave',
                  align: 'right',
                  render: (c) => figure(c, c.onLeave, '/attendance?filter=leave', 'On leave today'),
                },
                {
                  key: 'pendingApprovals',
                  header: 'Approvals',
                  align: 'right',
                  render: (c) => figure(c, c.pendingApprovals, '/approvals', 'Waiting for approval'),
                },
                {
                  key: 'exceptions',
                  header: 'Exceptions',
                  align: 'right',
                  render: (c) =>
                    figure(c, c.exceptions, withFilters('/attendance/exceptions', { from: monthStart, to: d.date }), 'Open exceptions'),
                },
                {
                  key: 'ot',
                  header: 'Overtime',
                  align: 'right',
                  render: (c) => figure(c, c.otMinutes, '/attendance/overtime', 'Overtime this month', minutesToHm(c.otMinutes)),
                },
                {
                  key: 'payroll',
                  header: 'Latest payroll',
                  render: (c) =>
                    !c.paySeen ? (
                      <Text size="xs" c="dimmed">
                        Hidden by the company
                      </Text>
                    ) : c.payroll ? (
                      <Stack gap={2} align="flex-start">
                        <StatusBadge status={c.payroll.status} />
                        <Text size="xs" c="dimmed">
                          {bsMonthLabel(c.payroll.bsYear, c.payroll.bsMonth)}
                        </Text>
                        <Text size="xs" className="num">
                          {whole(c.payroll.cost)}
                        </Text>
                      </Stack>
                    ) : (
                      <Text size="xs" c="dimmed">
                        No locked run yet
                      </Text>
                    ),
                },
              ]}
            />
          </div>
          <AttritionChart d={d} />
          {hasRole('admin') ? <PayPolicy onChange={() => setRefresh((n) => n + 1)} /> : null}
        </>
      ) : null}
    </Stack>
  );
}
