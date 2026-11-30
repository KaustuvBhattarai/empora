import { Button, Group, SegmentedControl, Stack, Text } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { ot as otApi } from '../../api';
import { useAuth } from '../../auth/AuthProvider';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { addDays, fmtDateLong, minutesToHm, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { capLine, OtRequestModal, useOtPolicy } from '../hr/otParts';

const VIEWS = [
  { value: 'requests', label: 'My requests' },
  { value: 'unapproved', label: 'Needs a request' },
  { value: 'slips', label: 'Overtime recorded' },
];
const SLIP_STATUS = {
  detected: 'Waiting for review',
  approved: 'Approved',
  rejected: 'Rejected',
  posted: 'Paid',
  comp_off: 'Substitute leave',
};
const DAY_TYPE = { holiday: 'Public holiday', weekly_off: 'Weekly off' };
/** Substitute leave for overtime minutes, as the server counts it: 8 hours a day, to two decimals. */
const subDays = (min) => Math.round((Number(min) / 480) * 100) / 100;
const hm = (m) => <span className="num">{m === null || m === undefined ? '—' : minutesToHm(m)}</span>;
const dateCell = (r) => (
  <Text size="sm" style={{ whiteSpace: 'nowrap' }}>
    {fmtDateLong(r.local_date)}
  </Text>
);

/** The employee's own overtime: ask for it, follow the decision, and see what was recorded from punches. */
export default function MyOvertimePage() {
  const { user } = useAuth();
  const me = user?.employeeId ?? '';
  const today = todayNpt();
  const [f, setF] = useUrlFilters({ view: 'requests', from: addDays(today, -30), to: today, request: false });
  const { view, from, to } = f;
  const policy = useOtPolicy();
  const cap = policy?.capDayMin ?? 240;
  const pastDays = policy?.pastDatedDays ?? 7;
  const reqQ = useQuery(() => otApi.requests({ scope: 'own', from, to }), [from, to]);
  const unQ = useQuery(() => otApi.unapproved({ scope: 'own', from, to }), [from, to]);
  const slipQ = useQuery(() => otApi.slips({ employeeId: me, from, to }), [me, from, to], { enabled: !!me });
  const reloadAll = async () => {
    await Promise.all([reqQ.reload(), unQ.reload(), slipQ.reload()]);
  };
  const [asking, setAsking] = useState(null);
  // ?request=true (Home's quick request, CH-25) opens the request form straight away.
  useEffect(() => {
    if (!f.request) return;
    setAsking({});
    setF({ request: false });
  }, [f.request]); // eslint-disable-line react-hooks/exhaustive-deps
  const [cancelRow, setCancelRow] = useState(null);
  const [swapRow, setSwapRow] = useState(null);
  // Under "employee's choice", approved public-holiday overtime can be swapped for leave until payroll calculates it.
  const canSwap = (s) => policy?.holidayWork === 'employee_choice' && s.day_type === 'holiday' && s.status === 'approved' && !s.pay_run;
  const requests = reqQ.data?.requests ?? [];
  const days = unQ.data?.days ?? [];
  const slips = slipQ.data?.slips ?? [];
  const oldest = addDays(today, -pastDays);

  const stats = [
    {
      key: 'pending',
      label: 'Waiting for a decision',
      value: reqQ.data ? requests.filter((r) => r.status === 'pending').length : null,
      help: 'Your overtime requests in this date range that nobody has decided yet.',
      onClick: () => setF({ view: 'requests' }),
      active: view === 'requests',
    },
    {
      key: 'unapproved',
      label: 'Worked without approval',
      value: unQ.data ? days.length : null,
      tone: days.length ? 'warn' : undefined,
      help: 'Days where you worked overtime that counts as zero until a pre-approval is granted.',
      onClick: () => setF({ view: 'unapproved' }),
      active: view === 'unapproved',
    },
    {
      key: 'approved',
      label: 'Approved overtime',
      value: slipQ.data
        ? minutesToHm(slips.reduce((n, s) => n + (s.status === 'approved' || s.status === 'posted' ? Number(s.approved_min) || 0 : 0), 0))
        : null,
      help: 'Overtime approved for pay in this date range (comp-off is shown in the list, not counted here).',
      onClick: () => setF({ view: 'slips' }),
      active: view === 'slips',
    },
  ];

  return (
    <Stack gap="md">
      <PageHeader
        title="My overtime"
        subtitle={
          policy?.requirePreapproval === false
            ? `Overtime is counted from your punches and reviewed by your manager. ${capLine(policy)}`
            : `Overtime counts only once it is approved: ask before you work it, or within ${pastDays} days after. ${capLine(policy)}`
        }
        actions={
          <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setAsking({})}>
            Ask for overtime
          </Button>
        }
      />
      <StatStrip stats={stats} label="My overtime summary" />
      <Group gap="xs" wrap="wrap" align="center">
        <SegmentedControl value={view} onChange={(v) => setF({ view: v })} data={VIEWS} aria-label="Show" />
        <DateField value={from} onChange={(v) => setF({ from: v })} w={170} placeholder="From" {...(to ? { maxDate: to } : {})} />
        <Text size="sm" c="dimmed">
          to
        </Text>
        <DateField value={to} onChange={(v) => setF({ to: v })} w={170} placeholder="To" {...(from ? { minDate: from } : {})} />
      </Group>

      {view === 'requests' ? (
        <DataTable
          rows={requests}
          rowKey={(r) => r.id}
          loading={reqQ.loading}
          error={reqQ.error}
          onRetry={reqQ.reload}
          emptyTitle="No overtime requests in this range"
          emptyHint="Ask for overtime before you work it, so it counts towards your pay."
          emptyAction={{ label: 'Ask for overtime', onClick: () => setAsking({}) }}
          columns={[
            { key: 'date', header: 'Date', render: dateCell },
            { key: 'req', header: 'Asked', align: 'right', render: (r) => hm(r.requested_min) },
            { key: 'apr', header: 'Approved', align: 'right', render: (r) => hm(r.approved_min) },
            { key: 'worked', header: 'Worked', align: 'right', render: (r) => hm(r.day_ot_min) },
            { key: 'status', header: 'Status', render: (r) => <StatusBadge status={r.status} /> },
            {
              key: 'a',
              header: '',
              align: 'right',
              render: (r) =>
                r.status === 'pending' ? (
                  <Group gap={4} justify="flex-end" wrap="nowrap">
                    {r.can_edit ? (
                      <Button
                        size="xs"
                        variant="default"
                        onClick={() =>
                          setAsking({ id: r.id, localDate: r.local_date, requestedMin: r.requested_min, reason: r.reason ?? '' })
                        }
                      >
                        Change
                      </Button>
                    ) : null}
                    <Button size="xs" variant="subtle" color="red" onClick={() => setCancelRow(r)}>
                      Cancel
                    </Button>
                  </Group>
                ) : null,
            },
          ]}
        />
      ) : null}
      {view === 'unapproved' ? (
        <DataTable
          rows={days}
          rowKey={(d) => d.local_date}
          loading={unQ.loading}
          error={unQ.error}
          onRetry={unQ.reload}
          emptyTitle="Nothing is waiting for a request"
          emptyHint="Days where you worked overtime without an approved request show up here."
          columns={[
            { key: 'date', header: 'Date', render: dateCell },
            { key: 'raw', header: 'Worked beyond your shift', align: 'right', render: (d) => hm(d.raw_min) },
            {
              key: 'a',
              header: '',
              align: 'right',
              render: (d) =>
                d.local_date >= oldest ? (
                  <Button
                    size="xs"
                    variant="light"
                    onClick={() => setAsking({ localDate: d.local_date, requestedMin: Math.max(1, Math.min(Math.round(d.raw_min), cap)) })}
                  >
                    Ask for approval
                  </Button>
                ) : (
                  <Text size="xs" c="dimmed">
                    Older than {pastDays} days: ask HR
                  </Text>
                ),
            },
          ]}
        />
      ) : null}
      {view === 'slips' ? (
        <DataTable
          rows={slips}
          rowKey={(s) => s.id}
          loading={slipQ.loading}
          error={slipQ.error}
          onRetry={slipQ.reload}
          emptyTitle="No overtime recorded in this range"
          emptyHint="Overtime found from your punches shows up here once your day is calculated."
          columns={[
            {
              key: 'date',
              header: 'Date',
              render: (s) => (
                <Stack gap={0}>
                  {dateCell(s)}
                  {DAY_TYPE[s.day_type] ? (
                    <Text size="xs" c="dimmed">
                      {DAY_TYPE[s.day_type]}
                    </Text>
                  ) : null}
                </Stack>
              ),
            },
            { key: 'det', header: 'Detected', align: 'right', render: (s) => hm(s.detected_min) },
            { key: 'apr', header: 'Approved', align: 'right', render: (s) => hm(s.approved_min) },
            {
              key: 'status',
              header: 'Status',
              render: (s) => (
                <Stack gap={2}>
                  <StatusBadge status={s.status} label={SLIP_STATUS[s.status]} />
                  {s.pay_run && s.status === 'approved' ? (
                    <Text size="xs" c="dimmed">
                      Paid in the next pay run
                    </Text>
                  ) : null}
                </Stack>
              ),
            },
            {
              key: 'swap',
              header: '',
              align: 'right',
              render: (s) =>
                canSwap(s) ? (
                  <Button size="xs" variant="subtle" onClick={() => setSwapRow(s)}>
                    Take as leave
                  </Button>
                ) : null,
            },
          ]}
        />
      ) : null}

      <ConfirmDialog
        opened={!!cancelRow}
        title="Cancel this request?"
        message={
          cancelRow ? `Your request for ${minutesToHm(cancelRow.requested_min)} on ${fmtDateLong(cancelRow.local_date)} is withdrawn.` : ''
        }
        confirmLabel="Cancel request"
        onClose={() => setCancelRow(null)}
        onConfirm={async () => {
          try {
            await otApi.cancelRequest(cancelRow.id);
            toast.ok('Request cancelled.');
            setCancelRow(null);
            await reloadAll();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
      <ConfirmDialog
        opened={!!swapRow}
        title="Take substitute leave instead of pay?"
        message={
          swapRow
            ? `You get ${subDays(swapRow.approved_min)} day(s) of substitute leave for your work on ${fmtDateLong(swapRow.local_date)}, to use within 21 days, and this overtime is not paid. Only HR can undo it.`
            : ''
        }
        confirmLabel="Take substitute leave"
        color="blue"
        onClose={() => setSwapRow(null)}
        onConfirm={async () => {
          try {
            const r = await otApi.substituteLeave(swapRow.id);
            toast.ok(`${r.days} day(s) of substitute leave added; use it by ${fmtDateLong(r.expiresOn)}.`);
            setSwapRow(null);
            await reloadAll();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
      <OtRequestModal opened={!!asking} onClose={() => setAsking(null)} onDone={reloadAll} policy={policy} preset={asking} limitPast />
    </Stack>
  );
}
