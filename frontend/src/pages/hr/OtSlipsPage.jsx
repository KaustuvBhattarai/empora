import { Alert, Button, Group, Modal, NumberInput, SegmentedControl, Select, Stack, Text, Textarea } from '@mantine/core';
import { IconCheck, IconDownload, IconPlus, IconSettings, IconUserCheck, IconX } from '@tabler/icons-react';
import { useState } from 'react';
import { ot as otApi, settings as settingsApi, workflow as wfApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { CategoryBadge, StatusBadge } from '../../components/StatusBadge';
import { addDays, fmtAd, fmtDateLong, minutesToHm, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { initiatedBy, otFilters, timeRange, typeOption } from '../../lib/otTypes';
import { capLine, nextRunToast, OtRequestModal, useOtPolicy } from './otParts';
import { OtTypesDrawer } from './OtTypesDrawer';

const STATUS_OPTS = [
  { value: 'detected', label: 'Needs review' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'posted', label: 'Posted to payroll' },
  { value: 'comp_off', label: 'Comp-off' },
];
const REQUEST_STATUS_OPTS = [
  { value: 'pending', label: 'Waiting for a decision' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'cancelled', label: 'Cancelled' },
];
const VIEWS = [
  { value: 'slips', label: 'Overtime worked' },
  { value: 'requests', label: 'Pre-approvals' },
  { value: 'unapproved', label: 'Worked without approval' },
];
const PAY_RUN = { computed: 'Pay run calculated', locked: 'Pay run locked' };

const dayType = (t) => {
  const s = t
    .replace(/_/g, ' ')
    .replace(/([a-z])([A-Z])/g, '$1 $2')
    .toLowerCase();
  return s.charAt(0).toUpperCase() + s.slice(1);
};
const who = (r) => (
  <>
    <Text size="sm" fw={500}>
      {r.name_en}
    </Text>
    <Text size="xs" c="dimmed">
      {r.emp_code}
    </Text>
  </>
);
const when = (r) => (
  <>
    <Text size="sm" style={{ whiteSpace: 'nowrap' }}>
      {fmtDateLong(r.local_date)}
    </Text>
    {r.day_type ? (
      <Text size="xs" c="dimmed">
        {dayType(r.day_type)}
      </Text>
    ) : null}
  </>
);
const hm = (m) => <span className="num">{m === null || m === undefined ? '—' : minutesToHm(m)}</span>;
/** A slip someone else decided meanwhile (409): say so and show the list as it is now. */
const decisionFailed = async (e, reload) => {
  toast.err(e, 'Not decided');
  if (e?.status === 409) await reload();
};

export default function OtSlipsPage() {
  const today = todayNpt();
  const [f, setF] = useUrlFilters({
    view: 'slips',
    status: 'detected',
    requestStatus: 'pending',
    from: addDays(today, -30),
    to: today,
    type: '',
    employee: '',
    branch: '',
    unit: '',
    types: '',
  });
  const { view, status, requestStatus, from, to } = f;
  const policy = useOtPolicy();
  const cap = policy?.capDayMin ?? 240;
  const range = { from, to };
  // Rigo's filters of both lists (AT-17): overtime type, employee, branch and department.
  const filters = otFilters(f);
  const fkey = JSON.stringify(filters);
  const typesQ = useQuery(() => otApi.types(), []);
  const branches = useQuery(() => settingsApi.branches(), []);
  const units = useQuery(() => settingsApi.orgUnits(), []);
  // Overtime types open from the page, or from a link (Rigo's Payroll, Options, Overtime Types).
  const typesOpen = f.types === '1';
  const setTypesOpen = (open) => setF({ types: open ? '1' : '' });
  const slipsQ = useQuery(() => otApi.slips({ ...range, ...filters, ...(status ? { status } : {}) }), [from, to, status, fkey]);
  const reviewQ = useQuery(() => otApi.slips({ ...range, status: 'detected' }), [from, to]);
  const reqQ = useQuery(
    () => otApi.requests({ ...range, ...filters, ...(requestStatus ? { status: requestStatus } : {}) }),
    [from, to, requestStatus, fkey],
  );
  const pendingQ = useQuery(() => otApi.requests({ status: 'pending' }), []);
  const unQ = useQuery(() => otApi.unapproved(range), [from, to]);
  const reloadAll = async () => {
    await Promise.all([slipsQ.reload(), reviewQ.reload(), reqQ.reload(), pendingQ.reload(), unQ.reload()]);
  };

  const [approve, setApprove] = useState(null); // { kind: 'slip' | 'request', row }
  const [approvedMin, setApprovedMin] = useState(0);
  const [reject, setReject] = useState(null);
  const [reason, setReason] = useState('');
  const [cancelRow, setCancelRow] = useState(null);
  const [asking, setAsking] = useState(null); // preset for the request modal, or {} for a new crew request
  const [busy, setBusy] = useState(null);
  const [selected, setSelected] = useState(new Set());

  const slips = slipsQ.data?.slips ?? [];
  const requests = reqQ.data?.requests ?? [];
  const days = unQ.data?.days ?? [];
  const setView = (v, extra = {}) => {
    setSelected(new Set());
    setF({ view: v, ...extra });
  };

  const approveSelectedSlips = async () => {
    setBusy('bulk');
    try {
      const { results } = await otApi.bulkApproveSlips([...selected], 'detected');
      const ok = results.filter((r) => r.approvedMin !== undefined);
      const failed = results.filter((r) => r.error);
      const late = ok.some((r) => r.nextRun);
      const asLeave = ok.filter((r) => r.substituteLeave).length;
      const text = `${ok.length} approved${asLeave ? ` (${asLeave} public-holiday ${asLeave === 1 ? 'one' : 'ones'} as substitute leave)` : ''}${
        failed.length ? `, ${failed.length} not approved (${failed[0].error})` : ''
      }.`;
      if (late || failed.length)
        toast.info(late ? `${text} Some fall in a calculated pay run and are paid in the next one.` : text, 'Overtime');
      else toast.ok(text);
      setSelected(new Set());
      await reloadAll();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(null);
    }
  };
  const approveSelectedRequests = async () => {
    setBusy('bulk');
    try {
      const chosen = requests.filter((r) => selected.has(r.id) && r.workflow_instance_id);
      const { results } = await wfApi.bulkApprove(chosen.map((r) => r.workflow_instance_id));
      const failed = results.filter((r) => r.error);
      if (failed.length)
        toast.info(`${results.length - failed.length} approved, ${failed.length} not (${failed[0].error}).`, 'Pre-approvals');
      else toast.ok(`${results.length} approved.`);
      setSelected(new Set());
      await reloadAll();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(null);
    }
  };

  const empCsv = (r) => `${r.emp_code} ${r.name_en}`;
  const typeCol = {
    key: 'type',
    header: 'Type',
    csv: (r) => r.ot_type_name ?? '',
    render: (r) => (
      <Text size="sm" c={r.ot_type_name ? undefined : 'dimmed'}>
        {r.ot_type_name ?? '—'}
      </Text>
    ),
  };
  const slipColumns = [
    { key: 'emp', header: 'Employee', render: who, csv: empCsv },
    { key: 'date', header: 'Date', render: when, csv: (s) => s.local_date },
    typeCol,
    { key: 'det', header: 'Detected', align: 'right', render: (s) => hm(s.detected_min), csv: (s) => s.detected_min },
    {
      key: 'pre',
      header: 'Pre-approved',
      align: 'right',
      render: (s) =>
        s.request_status === 'pending' ? (
          <Text size="xs" c="dimmed">
            Request pending
          </Text>
        ) : (
          hm(s.preapproved_min)
        ),
    },
    { key: 'apr', header: 'Approved', align: 'right', render: (s) => hm(s.approved_min), csv: (s) => s.approved_min ?? '' },
    {
      key: 'status',
      header: 'Status',
      csv: (s) => s.status,
      render: (s) => (
        <Stack gap={2}>
          <StatusBadge status={s.status} />
          {s.pay_run && (s.status === 'detected' || s.status === 'approved') ? (
            <Text size="xs" c="dimmed">
              {PAY_RUN[s.pay_run]}: paid in the next run
            </Text>
          ) : null}
        </Stack>
      ),
    },
    {
      key: 'a',
      header: '',
      align: 'right',
      render: (s) =>
        s.status === 'detected' || s.status === 'approved' ? (
          <Group gap={4} justify="flex-end" wrap="nowrap">
            {s.status === 'detected' ? (
              <Button
                size="xs"
                variant="light"
                leftSection={<IconCheck size={14} stroke={1.8} />}
                onClick={() => {
                  setApprove({ kind: 'slip', row: s });
                  setApprovedMin(Math.min(s.detected_min, cap));
                }}
              >
                Approve
              </Button>
            ) : null}
            <Button
              size="xs"
              variant="default"
              loading={busy === s.id}
              onClick={async () => {
                setBusy(s.id);
                try {
                  const r = await otApi.compOff(s.id, s.status);
                  toast.ok(`Credited ${r.days} ${Number(r.days) === 1 ? 'day' : 'days'} of comp-off, expires ${fmtAd(r.expiresOn)}.`);
                  await reloadAll();
                } catch (e) {
                  await decisionFailed(e, reloadAll);
                } finally {
                  setBusy(null);
                }
              }}
            >
              Give comp-off
            </Button>
            <Button size="xs" variant="subtle" color="red" onClick={() => setReject({ kind: 'slip', row: s })}>
              Reject
            </Button>
          </Group>
        ) : null,
    },
  ];

  const requestColumns = [
    { key: 'emp', header: 'Employee', render: who, csv: empCsv },
    { key: 'date', header: 'Date', render: when, csv: (r) => r.local_date },
    typeCol,
    {
      key: 'time',
      header: 'Start and end',
      csv: (r) => timeRange(r.start_time, r.end_time),
      render: (r) => (
        <Text size="sm" className="num" c={r.start_time ? undefined : 'dimmed'} style={{ whiteSpace: 'nowrap' }}>
          {timeRange(r.start_time, r.end_time) || '—'}
        </Text>
      ),
    },
    { key: 'req', header: 'Asked', align: 'right', render: (r) => hm(r.requested_min), csv: (r) => r.requested_min },
    { key: 'apr', header: 'Approved', align: 'right', render: (r) => hm(r.approved_min), csv: (r) => r.approved_min ?? '' },
    {
      key: 'worked',
      header: 'Worked',
      align: 'right',
      render: (r) => (
        <Stack gap={0} align="flex-end">
          {hm(r.day_ot_min)}
          {r.slip_status ? (
            <Text size="xs" c="dimmed">
              Slip {STATUS_OPTS.find((o) => o.value === r.slip_status)?.label.toLowerCase() ?? r.slip_status}
            </Text>
          ) : null}
        </Stack>
      ),
    },
    {
      key: 'reason',
      header: 'Reason',
      render: (r) => <Text size="sm">{r.reason || '—'}</Text>,
      hideOnMobile: true,
      csv: (r) => r.reason ?? '',
    },
    {
      key: 'status',
      header: 'Status',
      csv: (r) => `${r.status}${r.assigned ? ' (Admin)' : ''}`,
      render: (r) => (
        <Group gap={6} wrap="nowrap">
          <StatusBadge status={r.status} />
          {r.assigned ? <CategoryBadge size="sm">{initiatedBy(r)}</CategoryBadge> : null}
        </Group>
      ),
    },
    {
      key: 'a',
      header: '',
      align: 'right',
      render: (r) =>
        r.status === 'pending' ? (
          <Group gap={4} justify="flex-end" wrap="nowrap">
            {r.can_decide ? (
              <>
                <Button
                  size="xs"
                  variant="light"
                  leftSection={<IconCheck size={14} stroke={1.8} />}
                  onClick={() => {
                    setApprove({ kind: 'request', row: r });
                    setApprovedMin(Math.min(r.requested_min, cap));
                  }}
                >
                  Approve
                </Button>
                <Button size="xs" variant="subtle" color="red" onClick={() => setReject({ kind: 'request', row: r })}>
                  Reject
                </Button>
              </>
            ) : null}
            {r.can_edit ? (
              <Button
                size="xs"
                variant="default"
                onClick={() =>
                  setAsking({
                    id: r.id,
                    employeeId: r.employee_id,
                    localDate: r.local_date,
                    requestedMin: r.requested_min,
                    reason: r.reason ?? '',
                  })
                }
              >
                Change
              </Button>
            ) : null}
            <Button size="xs" variant="subtle" onClick={() => setCancelRow(r)}>
              Cancel
            </Button>
          </Group>
        ) : null,
    },
  ];

  const dayColumns = [
    { key: 'emp', header: 'Employee', render: who },
    { key: 'date', header: 'Date', render: when },
    { key: 'raw', header: 'Worked beyond the shift', align: 'right', render: (d) => hm(d.raw_min) },
    {
      key: 'a',
      header: '',
      align: 'right',
      render: (d) => (
        <Button
          size="xs"
          variant="light"
          onClick={() =>
            setAsking({
              employeeId: d.employee_id,
              localDate: d.local_date,
              requestedMin: Math.max(1, Math.min(Math.round(d.raw_min), cap)),
            })
          }
        >
          File pre-approval
        </Button>
      ),
    },
  ];

  const stats = [
    {
      key: 'review',
      label: 'Overtime to review',
      value: reviewQ.data ? reviewQ.data.slips.length : null,
      tone: 'warn',
      help: 'Overtime found from punches in this date range that nobody has approved, rejected or turned into comp-off yet.',
      onClick: () => setView('slips', { status: 'detected' }),
      active: view === 'slips' && status === 'detected',
    },
    {
      key: 'pending',
      label: 'Pre-approvals waiting',
      value: pendingQ.data ? pendingQ.data.requests.length : null,
      help: 'Overtime requests, on any date, still waiting for a decision.',
      onClick: () => setView('requests', { requestStatus: 'pending' }),
      active: view === 'requests' && requestStatus === 'pending',
    },
    {
      key: 'unapproved',
      label: 'Worked without approval',
      value: unQ.data ? unQ.data.days.length : null,
      tone: policy?.requirePreapproval ? 'warn' : undefined,
      help: 'Days in this date range where overtime was worked but counts as zero because no pre-approval was filed.',
      onClick: () => setView('unapproved'),
      active: view === 'unapproved',
    },
  ];

  const approveRow = approve?.row;
  const approveMax = approveRow ? Math.min(cap, approve.kind === 'slip' ? approveRow.detected_min : approveRow.requested_min) : cap;
  return (
    <Stack gap="md">
      <PageHeader
        title="Overtime"
        subtitle={`Only approved hours reach payroll. ${capLine(policy)} Where policy allows, convert overtime to comp-off instead of pay (Sec 42, to be used within 21 days).`}
        actions={
          <Group gap="xs">
            <Button leftSection={<IconUserCheck size={16} stroke={1.6} />} onClick={() => setAsking({ assign: true })}>
              Assign overtime
            </Button>
            <Button variant="default" leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setAsking({})}>
              Ask for overtime
            </Button>
            <Button variant="default" leftSection={<IconSettings size={16} stroke={1.6} />} onClick={() => setTypesOpen(true)}>
              Overtime types
            </Button>
            <Button
              variant="default"
              leftSection={<IconDownload size={16} stroke={1.6} />}
              disabled={!from || !to}
              onClick={() => from && to && otApi.registerCsv(from, to, status || undefined).catch((e) => toast.err(e))}
            >
              Export CSV
            </Button>
          </Group>
        }
      />
      <StatStrip stats={stats} label="Overtime summary" />
      <Group gap="xs" wrap="wrap" align="center">
        <SegmentedControl value={view} onChange={(v) => setView(v)} data={VIEWS} aria-label="Show" />
        <DateField value={from} onChange={(v) => setF({ from: v })} w={170} placeholder="From" {...(to ? { maxDate: to } : {})} />
        <Text size="sm" c="dimmed">
          to
        </Text>
        <DateField value={to} onChange={(v) => setF({ to: v })} w={170} placeholder="To" {...(from ? { minDate: from } : {})} />
        {view === 'slips' ? (
          <Select
            value={status || null}
            onChange={(v) => setF({ status: v ?? '' })}
            data={STATUS_OPTS}
            clearable
            placeholder="Any status"
            w={180}
            aria-label="Filter by status"
          />
        ) : null}
        {view === 'requests' ? (
          <Select
            value={requestStatus || null}
            onChange={(v) => setF({ requestStatus: v ?? '' })}
            data={REQUEST_STATUS_OPTS}
            clearable
            placeholder="Any status"
            w={210}
            aria-label="Filter requests by status"
          />
        ) : null}
      </Group>
      {view !== 'unapproved' ? (
        <Group gap="xs" wrap="wrap" align="center">
          <Select
            value={f.type || null}
            onChange={(v) => setF({ type: v ?? '' })}
            data={(typesQ.data?.types ?? []).map(typeOption)}
            clearable
            placeholder="Any overtime type"
            w={200}
            aria-label="Filter by overtime type"
          />
          <EmployeePicker
            value={f.employee || null}
            onChange={(v) => setF({ employee: v ?? '' })}
            label={null}
            placeholder="Anyone"
            status="all"
            clearable
            w={220}
            aria-label="Filter by employee"
          />
          <Select
            value={f.branch || null}
            onChange={(v) => setF({ branch: v ?? '' })}
            data={(branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
            clearable
            placeholder="All branches"
            w={180}
            aria-label="Filter by branch"
          />
          <Select
            value={f.unit || null}
            onChange={(v) => setF({ unit: v ?? '' })}
            data={(units.data?.orgUnits ?? [])
              .filter((u) => u.kind === 'department')
              .map((u) => ({ value: u.id, label: u.name_en }))
              .sort((a, b) => a.label.localeCompare(b.label))}
            clearable
            searchable
            placeholder="All departments"
            w={200}
            aria-label="Filter by department"
          />
        </Group>
      ) : null}

      {view === 'slips' ? (
        <DataTable
          rows={slips}
          rowKey={(s) => s.id}
          loading={slipsQ.loading}
          error={slipsQ.error}
          onRetry={slipsQ.reload}
          selectable={status === 'detected'}
          selected={selected}
          onSelect={setSelected}
          bulkBar={
            <Button size="xs" leftSection={<IconCheck size={14} stroke={1.8} />} loading={busy === 'bulk'} onClick={approveSelectedSlips}>
              Approve at detected minutes
            </Button>
          }
          exportCsv={{ filename: `overtime-worked-${from}_${to}` }}
          emptyTitle={status === 'detected' ? 'No overtime waiting for review' : 'No overtime in this range'}
          emptyHint={
            status === 'detected'
              ? 'Overtime detected from punches shows up here for approval.'
              : 'Try a wider date range or another status.'
          }
          columns={slipColumns}
        />
      ) : null}
      {view === 'requests' ? (
        <DataTable
          rows={requests}
          rowKey={(r) => r.id}
          loading={reqQ.loading}
          error={reqQ.error}
          onRetry={reqQ.reload}
          selectable={requestStatus === 'pending' && requests.some((r) => r.can_decide)}
          selected={selected}
          onSelect={setSelected}
          bulkBar={
            <Button
              size="xs"
              leftSection={<IconCheck size={14} stroke={1.8} />}
              loading={busy === 'bulk'}
              onClick={approveSelectedRequests}
            >
              Approve as asked
            </Button>
          }
          exportCsv={{ filename: `overtime-requests-${from}_${to}` }}
          emptyTitle="No overtime requests here"
          emptyHint="Requests made before overtime is worked show up here for a decision."
          columns={requestColumns}
        />
      ) : null}
      {view === 'unapproved' ? (
        <DataTable
          rows={days}
          rowKey={(d) => `${d.employee_id}:${d.local_date}`}
          loading={unQ.loading}
          error={unQ.error}
          onRetry={unQ.reload}
          emptyTitle="No overtime is waiting for a pre-approval"
          emptyHint={
            policy && !policy.requirePreapproval
              ? 'Pre-approval is not required in this company, so overtime is counted as detected.'
              : 'Days where people worked overtime without an approved request show up here.'
          }
          columns={dayColumns}
        />
      ) : null}

      <Modal opened={!!approve} onClose={() => setApprove(null)} title="Approve overtime" centered>
        <Stack>
          {approveRow ? (
            <Text size="sm" c="dimmed">
              {approveRow.name_en}, {fmtDateLong(approveRow.local_date)}.{' '}
              {approve.kind === 'slip'
                ? `Detected ${minutesToHm(approveRow.detected_min)}.`
                : `Asked for ${minutesToHm(approveRow.requested_min)}.`}
            </Text>
          ) : null}
          <NumberInput
            label="Approved minutes"
            value={approvedMin}
            onChange={setApprovedMin}
            min={0}
            max={approveMax}
            step={15}
            description={`Cannot exceed the ${approve?.kind === 'slip' ? 'detected' : 'requested'} minutes or the daily cap of ${minutesToHm(cap)}.`}
          />
          {approve?.kind === 'slip' && approveRow?.pay_run ? (
            <Alert variant="light" color="blue">
              The pay run for this period is already {approveRow.pay_run === 'locked' ? 'locked' : 'calculated'}, so approved overtime is
              paid in the next pay run.
            </Alert>
          ) : null}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setApprove(null)}>
              Cancel
            </Button>
            <Button
              leftSection={<IconCheck size={16} stroke={1.6} />}
              disabled={Number(approvedMin) > approveMax}
              onClick={async () => {
                if (!approve) return;
                try {
                  if (approve.kind === 'slip') {
                    const r = await otApi.approveSlip(approveRow.id, Number(approvedMin), approveRow.status);
                    if (r.substituteLeave)
                      toast.ok(
                        `Approved as ${r.substituteLeave.days} day(s) of substitute leave (the holiday-work setting), to use by ${fmtAd(r.substituteLeave.expiresOn)}.`,
                      );
                    else nextRunToast(r, 'Overtime approved.');
                  } else {
                    await wfApi.approve(approveRow.workflow_instance_id, { approvedMin: Number(approvedMin) });
                    toast.ok('Pre-approval granted. The day is recalculated with it.');
                  }
                  setApprove(null);
                  await reloadAll();
                } catch (e) {
                  await decisionFailed(e, reloadAll);
                }
              }}
            >
              Approve {minutesToHm(Number(approvedMin) || 0)}
            </Button>
          </Group>
        </Stack>
      </Modal>
      <Modal
        opened={!!reject}
        onClose={() => setReject(null)}
        title={reject?.kind === 'request' ? 'Reject the request' : 'Reject overtime'}
        centered
      >
        <Stack>
          {reject ? (
            <Text size="sm" c="dimmed">
              {reject.row.name_en}, {fmtDateLong(reject.row.local_date)}. The employee will see your reason.
            </Text>
          ) : null}
          <Textarea
            label="Reason"
            description="At least 3 characters."
            required
            value={reason}
            onChange={(e) => setReason(e.currentTarget.value)}
            autosize
            minRows={2}
            data-autofocus
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setReject(null)}>
              Cancel
            </Button>
            <Button
              color="red"
              leftSection={<IconX size={16} stroke={1.6} />}
              disabled={reason.trim().length < 3}
              onClick={async () => {
                if (!reject) return;
                try {
                  if (reject.kind === 'slip') await otApi.rejectSlip(reject.row.id, reason, reject.row.status);
                  else await wfApi.reject(reject.row.workflow_instance_id, reason);
                  toast.ok(reject.kind === 'slip' ? 'Overtime rejected.' : 'Request rejected.');
                  setReject(null);
                  setReason('');
                  await reloadAll();
                } catch (e) {
                  await decisionFailed(e, reloadAll);
                }
              }}
            >
              Reject
            </Button>
          </Group>
        </Stack>
      </Modal>
      <ConfirmDialog
        opened={!!cancelRow}
        title="Cancel this request?"
        message={
          cancelRow
            ? `${cancelRow.name_en}'s request for ${minutesToHm(cancelRow.requested_min)} on ${fmtDateLong(cancelRow.local_date)} is withdrawn.`
            : ''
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
      <OtRequestModal
        opened={!!asking}
        onClose={() => setAsking(null)}
        onDone={reloadAll}
        policy={policy}
        crew={!asking?.id && !asking?.assign}
        assign={!!asking?.assign}
        preset={asking?.assign ? null : asking}
      />
      <OtTypesDrawer opened={typesOpen} onClose={() => setTypesOpen(false)} onChanged={() => void typesQ.reload()} />
    </Stack>
  );
}
