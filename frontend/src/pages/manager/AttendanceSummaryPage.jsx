import { Alert, Button, Group, SegmentedControl, Select, Stack, Table, Tabs, Text, UnstyledButton } from '@mantine/core';
import { IconDownload } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { reports as reportsApi } from '../../api';
import { get } from '../../api/client';
import { useAuth } from '../../auth/AuthProvider';
import { DayDrawer } from '../../components/attendance/DayDrawer';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { ErrorState } from '../../components/feedback';
import { PageHeader } from '../../components/PageHeader';
import { periodProblem, shortExcess, splitGrid, thisBsMonthSoFar } from '../../lib/attendanceSummary';
import { todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const TOTALS = [
  ['t_present', 'P'],
  ['t_leave', 'Leave'],
  ['t_absent', 'ABS'],
  ['t_upl', 'UPL'],
  ['t_travel', 'Travel'],
];
const OFF = new Set(['WH', 'NH', 'OFF']);
const sticky = { position: 'sticky', left: 0, zIndex: 1, background: 'var(--mantine-color-body)' };

/** The code grid: head-count rows on top, a sticky name column, a cell per day that opens the day. */
function Grid({ data, onOpen }) {
  const { heads, people } = splitGrid(data.rows);
  const days = data.days ?? [];
  return (
    <Table.ScrollContainer minWidth={260 + days.length * 64}>
      <Table withColumnBorders verticalSpacing={4} horizontalSpacing="xs" aria-label="Attendance summary" fz="xs">
        <Table.Thead>
          <Table.Tr>
            <Table.Th style={sticky}>Name</Table.Th>
            {days.map((d) => (
              <Table.Th key={d.key} ta="center" className="num">
                <div>{(d.bs ?? d.date).slice(5).replace('-', '/')}</div>
                <Text span size="xs" c="dimmed">
                  {d.weekday}
                </Text>
              </Table.Th>
            ))}
            {TOTALS.map(([k, label]) => (
              <Table.Th key={k} ta="right">
                {label}
              </Table.Th>
            ))}
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {heads.map((h) => (
            <Table.Tr key={h.name_en}>
              <Table.Td style={sticky}>
                <Text size="xs" c="dimmed">
                  {h.name_en}
                </Text>
              </Table.Td>
              {days.map((d) => (
                <Table.Td key={d.key} ta="center" className="num">
                  <Text size="xs" c="dimmed">
                    {h[d.key] || '—'}
                  </Text>
                </Table.Td>
              ))}
              {TOTALS.map(([k]) => (
                <Table.Td key={k} />
              ))}
            </Table.Tr>
          ))}
          {people.map((r) => (
            <Table.Tr key={r.employee_id}>
              <Table.Td style={sticky}>
                <Text size="sm" fw={500} lineClamp={1}>
                  {r.name_en}
                </Text>
                <Text size="xs" c="dimmed">
                  {r.emp_code}
                </Text>
              </Table.Td>
              {days.map((d) => (
                <Table.Td key={d.key} ta="center" p={0}>
                  <UnstyledButton
                    onClick={() => onOpen(r, d.date)}
                    aria-label={`${r.name_en}, ${d.date}: ${r[d.key] || 'not calculated'}`}
                    w="100%"
                    py={6}
                    px={4}
                  >
                    <Text size="xs" className="num" c={OFF.has(r[d.key]) ? 'dimmed' : undefined} style={{ whiteSpace: 'nowrap' }}>
                      {r[d.key] || '·'}
                    </Text>
                  </UnstyledButton>
                </Table.Td>
              ))}
              {TOTALS.map(([k]) => (
                <Table.Td key={k} ta="right" className="num">
                  {r[k]}
                </Table.Td>
              ))}
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}

const PERIODIC_COLUMNS = [
  { key: 'emp', header: 'Name', sticky: true, sortValue: (r) => r.name_en, render: (r) => `${r.name_en} (${r.emp_code})` },
  ...[
    ['total_days', 'Total days'],
    ['present', 'Present'],
    ['leave', 'Leave'],
    ['upl', 'UPL'],
    ['absent', 'Absent'],
    ['travel', 'Travel'],
    ['time_issue', 'Time issue'],
    ['late_in', 'Late in'],
    ['early_out', 'Early out'],
  ].map(([key, header]) => ({
    key,
    header,
    align: 'right',
    sortValue: (r) => Number(r[key]),
    render: (r) => <span className="num">{r[key]}</span>,
  })),
  ...[
    ['avg_in', 'Avg in'],
    ['avg_out', 'Avg out'],
    ['avg_hours', 'Avg hours'],
    ['worked_hours', 'Worked (h)'],
    ['expected_hours', 'Expected (h)'],
  ].map(([key, header]) => ({
    key,
    header,
    align: 'right',
    sortValue: (r) => r[key],
    render: (r) => <span className="num">{r[key] || '—'}</span>,
  })),
  {
    key: 'balance',
    header: 'Short or excess (h)',
    align: 'right',
    sortValue: (r) => Number(r.balance_hours),
    csv: (r) => shortExcess(r.balance_hours, r.short_excess),
    render: (r) => <span className="num">{shortExcess(r.balance_hours, r.short_excess)}</span>,
  },
];

/**
 * RigoHR's Attendance Summary (codes or in/out times per day, head-count by day) and Periodic Attendance Summary
 * ("Period totals"), for at most 92 days. URL: from, to, branchId, orgUnitId, employeeId, view (codes|times), tab.
 */
export default function AttendanceSummaryPage() {
  const today = todayNpt();
  const { hasRole } = useAuth();
  const start = thisBsMonthSoFar(today);
  const [f, setF] = useUrlFilters({
    from: start.from,
    to: start.to,
    branchId: '',
    orgUnitId: '',
    employeeId: '',
    view: 'codes',
    tab: 'grid',
  });
  const [lookups, setLookups] = useState({ branches: [], units: [] });
  const [open, setOpen] = useState(null);
  const [busy, setBusy] = useState(false);
  const hr = hasRole('hr');
  const problem = periodProblem(f.from, f.to);
  const tab = f.tab === 'periodic' ? 'periodic' : 'grid';
  const name = tab === 'grid' ? 'attendance-matrix' : 'attendance-periodic';
  const params = {
    from: f.from,
    to: f.to,
    branchId: f.branchId || undefined,
    orgUnitId: f.orgUnitId || undefined,
    employeeId: f.employeeId || undefined,
    ...(tab === 'grid' ? { view: f.view === 'times' ? 'times' : 'codes' } : {}),
  };
  const key = JSON.stringify([name, params]);
  const q = useQuery(() => reportsApi.json(name, params), [key], { enabled: !problem });
  useEffect(() => {
    if (!hr) return;
    get('/people/structure')
      .then((r) =>
        setLookups({
          branches: r.branches.map((b) => ({ value: b.id, label: b.name_en })),
          units: r.units.map((u) => ({ value: u.id, label: u.name_en })),
        }),
      )
      .catch(() => {});
  }, [hr]);
  const download = async () => {
    setBusy(true);
    try {
      await reportsApi.csv(name, params, `${tab === 'grid' ? 'attendance-summary' : 'periodic-attendance'}-${f.from}_${f.to}.csv`);
    } catch (e) {
      toast.err(e, 'Download failed');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="lg">
      <PageHeader
        title="Attendance summary"
        subtitle="Each person's days as codes or times, with the period's totals."
        actions={
          <Button
            variant="default"
            leftSection={<IconDownload size={16} stroke={1.6} />}
            onClick={download}
            loading={busy}
            disabled={!!problem}
          >
            Download CSV
          </Button>
        }
      />
      <Group gap="sm" align="flex-end" wrap="wrap">
        <DateField label="From" value={f.from} onChange={(v) => setF({ from: v || start.from })} w={{ base: '100%', sm: 170 }} />
        <DateField label="To" value={f.to} onChange={(v) => setF({ to: v || start.to })} w={{ base: '100%', sm: 170 }} />
        {hr ? (
          <>
            <Select
              label="Branch"
              placeholder="All branches"
              data={lookups.branches}
              value={f.branchId || null}
              onChange={(v) => setF({ branchId: v || '' })}
              clearable
              searchable
              w={{ base: '100%', sm: 190 }}
            />
            <Select
              label="Department"
              placeholder="All departments"
              data={lookups.units}
              value={f.orgUnitId || null}
              onChange={(v) => setF({ orgUnitId: v || '' })}
              clearable
              searchable
              w={{ base: '100%', sm: 210 }}
            />
          </>
        ) : null}
        <EmployeePicker
          label="Employee"
          placeholder="Everyone"
          status="all"
          value={f.employeeId || null}
          onChange={(v) => setF({ employeeId: v || '' })}
          clearable
          w={{ base: '100%', sm: 240 }}
        />
      </Group>
      {problem ? <Alert color="gray">{problem}</Alert> : null}
      <Tabs value={tab} onChange={(v) => setF({ tab: v })} keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="grid">Day codes</Tabs.Tab>
          <Tabs.Tab value="periodic">Period totals</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="grid" pt="md">
          <Stack gap="sm">
            <SegmentedControl
              value={f.view === 'times' ? 'times' : 'codes'}
              onChange={(v) => setF({ view: v })}
              data={[
                { value: 'codes', label: 'Codes' },
                { value: 'times', label: 'Times' },
              ]}
              w="fit-content"
            />
            <Text size="xs" c="dimmed">
              P present · ABS absent · WH weekly off · NH holiday · TRV travel · UPL unpaid leave · a leave code for leave · X/2 half a day
            </Text>
            {q.error ? (
              <ErrorState error={q.error} onRetry={q.reload} />
            ) : q.loading && !q.data ? (
              <Text size="sm" c="dimmed">
                Loading…
              </Text>
            ) : q.data && !problem ? (
              <Grid
                data={q.data}
                onOpen={(r, date) => setOpen({ person: { id: r.employee_id, name: r.name_en, code: r.emp_code }, date })}
              />
            ) : null}
          </Stack>
        </Tabs.Panel>
        <Tabs.Panel value="periodic" pt="md">
          <DataTable
            rows={problem ? [] : (q.data?.rows ?? [])}
            rowKey={(r) => r.employee_id}
            caption="Period totals"
            loading={q.loading}
            error={q.error}
            onRetry={q.reload}
            pageSize={50}
            columnsId="attendance-periodic"
            emptyTitle="No one in this period"
            emptyHint="Change the dates or the filters."
            columns={PERIODIC_COLUMNS}
          />
        </Tabs.Panel>
      </Tabs>
      {open ? <DayDrawer opened onClose={() => setOpen(null)} person={open.person} date={open.date} /> : null}
    </Stack>
  );
}
