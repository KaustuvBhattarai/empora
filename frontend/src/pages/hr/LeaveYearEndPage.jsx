import { Alert, Button, Group, SegmentedControl, Stack, Text } from '@mantine/core';
import { IconCalendarCheck } from '@tabler/icons-react';
import { useState } from 'react';
import { leave as leaveApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { fmtDateLong, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const SHOW = [
  { value: 'pending', label: 'To apply' },
  { value: 'lapse', label: 'Lapsing' },
  { value: 'all', label: 'Everything' },
];
const days = (n) => <span className="num">{Number(n).toFixed(2)}</span>;

/** Close the leave year: a dry run of what carries forward and what lapses, then apply it once (audited). */
export default function LeaveYearEndPage() {
  const today = todayNpt();
  const [f, setF] = useUrlFilters({ asOf: today, show: 'pending' });
  const q = useQuery(() => leaveApi.yearEnd(f.asOf), [f.asOf]);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const s = q.data?.summary;
  const all = q.data?.rows ?? [];
  const rows = all.filter((r) => (f.show === 'all' ? true : f.show === 'lapse' ? r.lapsed > 0 && !r.applied : !r.applied));
  const apply = async () => {
    setBusy(true);
    try {
      const r = await leaveApi.applyYearEnd(f.asOf);
      toast.ok(
        `${r.postings} ledger ${r.postings === 1 ? 'entry' : 'entries'} posted: ${r.summary.carriedDays} days carried forward, ${r.summary.lapsedDays} lapsed.`,
      );
      setConfirm(false);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const stats = [
    {
      key: 'pending',
      label: 'Balances to close',
      value: s ? s.pending : null,
      help: 'Employee leave balances whose leave year has ended and that are not closed yet.',
      onClick: () => setF({ show: 'pending' }),
      active: f.show === 'pending',
    },
    {
      key: 'lapse',
      label: 'Days that will lapse',
      value: s ? s.lapsedDays : null,
      tone: s && s.lapsedDays > 0 ? 'warn' : undefined,
      help: 'Days of leave types that do not carry forward, and days above a type’s maximum balance.',
      onClick: () => setF({ show: 'lapse' }),
      active: f.show === 'lapse',
    },
    {
      key: 'carried',
      label: 'Days carried forward',
      value: s ? s.carriedDays : null,
      help: 'Days moved into the new leave year, up to each type’s maximum balance.',
    },
    { key: 'employees', label: 'Employees', value: s ? s.employees : null, help: 'People with a balance still to close.' },
  ];
  return (
    <Stack gap="md">
      <PageHeader
        title="Leave year-end"
        subtitle={`Each employee's leave year is closed on its last day (${
          s?.mode === 'anniversary' ? 'the year from their joining date' : 'the fiscal year, ending in Ashadh'
        }, from the leave settings). Review the dry run, then apply it; applying twice posts nothing new.`}
        actions={
          <Button
            leftSection={<IconCalendarCheck size={16} stroke={1.6} />}
            disabled={!s || s.pending === 0}
            onClick={() => setConfirm(true)}
          >
            Apply year-end
          </Button>
        }
      />
      <StatStrip stats={stats} label="Year-end summary" />
      <Group gap="xs" wrap="wrap" align="flex-end">
        <DateField label="Leave years ended by" value={f.asOf} onChange={(v) => setF({ asOf: v || today })} w={200} maxDate={today} />
        <SegmentedControl value={f.show} onChange={(v) => setF({ show: v })} data={SHOW} aria-label="Show" />
      </Group>
      {s && s.applied > 0 && s.pending === 0 ? (
        <Alert variant="light" color="teal">
          Every leave year that ended by {fmtDateLong(f.asOf)} is closed.
        </Alert>
      ) : null}
      <DataTable
        rows={rows}
        rowKey={(r) => `${r.employeeId}:${r.leaveTypeId}`}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle={f.show === 'all' ? 'No balances to close' : 'Nothing left to apply'}
        emptyHint="Balances appear here once an employee's leave year has ended."
        columns={[
          {
            key: 'emp',
            header: 'Employee',
            render: (r) => (
              <>
                <Text size="sm" fw={500}>
                  {r.nameEn}
                </Text>
                <Text size="xs" c="dimmed">
                  {r.empCode}
                </Text>
              </>
            ),
          },
          { key: 'type', header: 'Leave type', render: (r) => r.typeName },
          { key: 'end', header: 'Year ended', render: (r) => <span style={{ whiteSpace: 'nowrap' }}>{fmtDateLong(r.yearEnd)}</span> },
          { key: 'bal', header: 'Balance', align: 'right', render: (r) => days(r.balance) },
          {
            key: 'carry',
            header: 'Carried forward',
            align: 'right',
            render: (r) => (
              <Stack gap={0} align="flex-end">
                {days(r.carried)}
                {r.carriedExpiresOn ? (
                  <Text size="xs" c="dimmed">
                    expires {fmtDateLong(r.carriedExpiresOn)}
                  </Text>
                ) : null}
              </Stack>
            ),
          },
          {
            key: 'lapse',
            header: 'Lapses',
            align: 'right',
            render: (r) => (
              <Stack gap={0} align="flex-end">
                {days(r.lapsed)}
                {r.overCap ? (
                  <Text size="xs" c="dimmed">
                    above the maximum{r.encashable ? '; pay out (Sec 49(3))' : ''}
                  </Text>
                ) : null}
              </Stack>
            ),
          },
          {
            key: 'state',
            header: 'Status',
            render: (r) => <StatusBadge status={r.applied ? 'approved' : 'pending'} label={r.applied ? 'Applied' : 'To apply'} />,
          },
        ]}
      />
      <ConfirmDialog
        opened={confirm}
        title="Apply the year-end?"
        message={
          s
            ? `${s.carriedDays} days carry forward and ${s.lapsedDays} days lapse for ${s.employees} ${
                s.employees === 1 ? 'employee' : 'employees'
              }. The ledger keeps every entry, and the run is recorded in the audit log.`
            : ''
        }
        confirmLabel={busy ? 'Applying…' : 'Apply year-end'}
        color="blue"
        onClose={() => setConfirm(false)}
        onConfirm={apply}
      />
    </Stack>
  );
}
