import { Alert, Button, Group, Modal, SegmentedControl, Stack, Text, Textarea } from '@mantine/core';
import { IconCalendarCheck } from '@tabler/icons-react';
import { useState } from 'react';
import { leave as leaveApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge, StatusPill } from '../../components/StatusBadge';
import { bsMonthLabel, fmtAd, fmtDateLong, todayNpt } from '../../lib/format';
import { ENCASHMENT_STATUS, fmtDays } from '../../lib/leaveBalances';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const SHOW = [
  { value: 'pending', label: 'To apply' },
  { value: 'paid', label: 'Paid out' },
  { value: 'lapse', label: 'Lapsing' },
  { value: 'all', label: 'Everything' },
  { value: 'payouts', label: 'Pay-outs' },
];
const days = (n) => <span className="num">{fmtDays(n)}</span>;
const FILTER = {
  pending: (r) => !r.applied,
  paid: (r) => r.encashed > 0,
  lapse: (r) => r.lapsed > 0 && !r.applied,
  all: () => true,
};

/**
 * Close the leave year (LV-3): a dry run of what carries forward, what is paid out and what lapses, by each type's
 * caps, then apply it once (audited). The paid-out days leave the balance and wait for a pay run as encashment lines.
 */
export default function LeaveYearEndPage() {
  const today = todayNpt();
  const [f, setF] = useUrlFilters({ asOf: today, show: 'pending' });
  const q = useQuery(() => leaveApi.yearEnd(f.asOf), [f.asOf]);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const s = q.data?.summary;
  const all = q.data?.rows ?? [];
  const rows = all.filter(FILTER[f.show] ?? FILTER.pending);
  const apply = async () => {
    setBusy(true);
    try {
      const r = await leaveApi.applyYearEnd(f.asOf);
      toast.ok(
        `${r.postings} ledger ${r.postings === 1 ? 'entry' : 'entries'} posted: ${fmtDays(r.summary.carriedDays)} days carried forward, ${fmtDays(r.summary.encashedDays)} paid out, ${fmtDays(r.summary.lapsedDays)} lapsed.`,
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
      help: 'Days of leave types that do not carry forward, and days above a type’s carry-forward and pay-out limits.',
      onClick: () => setF({ show: 'lapse' }),
      active: f.show === 'lapse',
    },
    {
      key: 'carried',
      label: 'Days carried forward',
      value: s ? s.carriedDays : null,
      help: 'Days moved into the new leave year, up to each type’s carry-forward limit.',
    },
    {
      key: 'paid',
      label: 'Days paid out',
      value: s ? s.encashedDays : null,
      help: 'Days above the carry-forward limit paid as leave encashment, up to each type’s year-end limit, through a pay run.',
      onClick: () => setF({ show: 'paid' }),
      active: f.show === 'paid',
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
      {f.show === 'payouts' ? <PayOuts /> : null}
      {s && s.applied > 0 && s.pending === 0 ? (
        <Alert variant="light" color="teal">
          Every leave year that ended by {fmtDateLong(f.asOf)} is closed.
        </Alert>
      ) : null}
      {f.show !== 'payouts' && (s?.byType ?? []).length > 1 ? (
        <DataTable
          rows={s.byType}
          rowKey={(r) => r.leaveTypeId}
          columns={[
            { key: 'type', header: 'Leave type', render: (r) => r.typeName },
            { key: 'n', header: 'Employees', align: 'right', nowrap: true, render: (r) => <span className="num">{r.employees}</span> },
            { key: 'bal', header: 'Balance', align: 'right', nowrap: true, render: (r) => days(r.balance) },
            { key: 'carry', header: 'Carried forward', align: 'right', nowrap: true, render: (r) => days(r.carried) },
            { key: 'paid', header: 'Paid out', align: 'right', nowrap: true, render: (r) => days(r.encashed) },
            { key: 'lapse', header: 'Lapses', align: 'right', nowrap: true, render: (r) => days(r.lapsed) },
          ]}
        />
      ) : null}
      {f.show === 'payouts' ? null : (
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
            { key: 'bal', header: 'Balance', align: 'right', nowrap: true, render: (r) => days(r.balance) },
            {
              key: 'carry',
              header: 'Carried forward',
              align: 'right',
              minWidth: 120,
              render: (r) => (
                <Stack gap={0} align="flex-end">
                  {days(r.carried)}
                  <Text size="xs" c="dimmed">
                    {r.carriedExpiresOn
                      ? `expires ${fmtDateLong(r.carriedExpiresOn)}`
                      : r.carryCap === null
                        ? 'no limit'
                        : `limit ${fmtDays(r.carryCap)}`}
                  </Text>
                </Stack>
              ),
            },
            {
              key: 'paid',
              header: 'Paid out',
              align: 'right',
              minWidth: 110,
              render: (r) => (
                <Stack gap={0} align="flex-end">
                  {days(r.encashed)}
                  <Text size="xs" c="dimmed">
                    {!r.encashable || r.encashCap === 0
                      ? 'not paid at year end'
                      : r.encashCap === null
                        ? 'no limit'
                        : `limit ${fmtDays(r.encashCap)}`}
                  </Text>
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
                      above the limits
                    </Text>
                  ) : null}
                </Stack>
              ),
            },
            {
              key: 'state',
              header: 'Status',
              nowrap: true,
              render: (r) => (
                <Stack gap={2}>
                  <StatusBadge status={r.applied ? 'approved' : 'pending'} label={r.applied ? 'Applied' : 'To apply'} />
                  {r.encashmentStatus ? (
                    <StatusPill tone={ENCASHMENT_STATUS[r.encashmentStatus]?.tone}>
                      {ENCASHMENT_STATUS[r.encashmentStatus]?.label}
                    </StatusPill>
                  ) : null}
                </Stack>
              ),
            },
          ]}
        />
      )}
      <ConfirmDialog
        opened={confirm}
        title="Apply the year-end?"
        message={
          s
            ? `${fmtDays(s.carriedDays)} days carry forward, ${fmtDays(s.encashedDays)} days are paid out and ${fmtDays(
                s.lapsedDays,
              )} days lapse for ${s.employees} ${s.employees === 1 ? 'employee' : 'employees'}. The paid-out days leave the balance now and wait for a pay run: include them on a regular run's Inputs step, or a final settlement pays them. The ledger keeps every entry, and the run is recorded in the audit log.`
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

/** The year-end encashment lines (LV-3): waiting for a pay run, paid, or not paid; a waiting one can be cancelled. */
function PayOuts() {
  const [status, setStatus] = useState('pending');
  const q = useQuery(() => leaveApi.encashments({ status }), [status]);
  const [cancel, setCancel] = useState(null);
  const [reason, setReason] = useState('');
  const doCancel = async () => {
    try {
      await leaveApi.cancelEncashment(cancel.id, reason.trim());
      toast.ok('Not paid: the days are back in the balance, dated the year end.');
      setCancel(null);
      setReason('');
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack gap="sm">
      <Group justify="space-between" wrap="wrap" gap="xs">
        <SegmentedControl
          value={status}
          onChange={setStatus}
          aria-label="Pay-outs"
          data={[
            { value: 'pending', label: 'Waiting' },
            { value: 'paid', label: 'Paid' },
            { value: 'cancelled', label: 'Not paid' },
            { value: 'all', label: 'All' },
          ]}
        />
        {q.data ? (
          <Text size="sm" c="dimmed">
            {fmtDays(q.data.days)} days
          </Text>
        ) : null}
      </Group>
      <DataTable
        rows={q.data?.lines ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle={status === 'pending' ? 'Nothing waiting for a pay run' : 'No pay-outs'}
        emptyHint="Days above the carry-forward limit are paid out when the year-end is applied."
        columns={[
          {
            key: 'emp',
            header: 'Employee',
            render: (r) => (
              <Stack gap={0}>
                <Text size="sm">{r.nameEn}</Text>
                <Text size="xs" c="dimmed">
                  {r.empCode}
                </Text>
              </Stack>
            ),
          },
          { key: 'type', header: 'Leave type', minWidth: 140, render: (r) => r.name },
          { key: 'end', header: 'Year ended', nowrap: true, render: (r) => fmtAd(r.yearEnd) },
          { key: 'bal', header: 'Balance', align: 'right', nowrap: true, render: (r) => days(r.balance) },
          { key: 'days', header: 'Days paid', align: 'right', nowrap: true, render: (r) => days(r.days) },
          {
            key: 'state',
            header: 'Status',
            nowrap: true,
            render: (r) => (
              <Stack gap={0}>
                <StatusPill tone={ENCASHMENT_STATUS[r.status]?.tone}>{ENCASHMENT_STATUS[r.status]?.label}</StatusPill>
                {r.payMonth ? (
                  <Text size="xs" c="dimmed">
                    {r.status === 'paid' ? 'paid in' : 'in the run of'} {bsMonthLabel(r.payMonth.bsYear, r.payMonth.bsMonth)}
                  </Text>
                ) : null}
                {r.cancelReason ? (
                  <Text size="xs" c="dimmed">
                    {r.cancelReason}
                  </Text>
                ) : null}
              </Stack>
            ),
          },
          {
            key: 'actions',
            header: '',
            align: 'right',
            render: (r) =>
              r.status === 'pending' ? (
                <Button size="compact-sm" variant="subtle" color="gray" onClick={() => setCancel(r)}>
                  Don&apos;t pay
                </Button>
              ) : null,
          },
        ]}
      />
      <Modal opened={Boolean(cancel)} onClose={() => setCancel(null)} title={<Text fw={600}>Don&apos;t pay these days?</Text>} centered>
        <Stack>
          <Text size="sm">
            {cancel ? `${fmtDays(cancel.days)} days of ${cancel.name} for ${cancel.nameEn}` : ''} go back to the balance, dated the year
            end, and no pay run pays them. A line in an approved run cannot be cancelled until the run is reopened.
          </Text>
          <Textarea label="Reason" required autosize minRows={2} value={reason} onChange={(e) => setReason(e.currentTarget.value)} />
          <Group justify="flex-end" gap="xs">
            <Button variant="default" onClick={() => setCancel(null)}>
              Cancel
            </Button>
            <Button disabled={reason.trim().length < 3} onClick={doCancel}>
              Don&apos;t pay
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
