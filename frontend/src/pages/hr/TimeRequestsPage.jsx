import {
  ActionIcon,
  Anchor,
  Button,
  Group,
  Modal,
  NumberInput,
  Pagination,
  Paper,
  Select,
  Stack,
  Table,
  Tabs,
  Text,
  Tooltip,
} from '@mantine/core';
import { IconBuilding, IconFileDownload, IconLayoutGrid, IconListDetails, IconPlus } from '@tabler/icons-react';
import { useDebouncedValue } from '@mantine/hooks';
import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { regularisation as regApi, settings as settingsApi, workflow as workflowApi } from '../../api';
import { ApprovalChainPreview } from '../../components/ApprovalChainPreview';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { PageHeader } from '../../components/PageHeader';
import { PersonAvatar } from '../../components/people/PersonAvatar';
import { StatusBadge } from '../../components/StatusBadge';
import { AssignTimeForm } from '../../components/TimeLines';
import { safe } from '../../lib/bs';
import { formatBs } from '@/lib/bs-calendar';
import { fmtDateShort, nptDateOf, splitNpt, todayNpt } from '../../lib/format';
import { pagerLabels } from '../../lib/table';
import { clockText, initiatedLabel, lineClock, requestRows, stepText } from '../../lib/timeRequests';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

/**
 * Leave & Time › Time Requests (RigoHR's /hr/leavetime/requests/time): tabs Request (nobody has acted yet), Pending (a
 * first level has approved, a later one has not), Approved, Rejected and All; filters for the day the request was made
 * (in the Nepali or the English calendar), employee, branch and department; one row per day asked for with Employee
 * name, Request on, Branch / Department, Requested for (BS, AD under it), Initiated By (Self, Manager or Admin), Device
 * in / out and Requested in / out, and Status; pages of 20; Assign Time and Download at the top. The details window
 * shows each day against the device record, one card per approval level and the approval flow. Overtime requests have
 * their own page (Overtime Requests), as in RigoHR.
 */

const TABS = [
  { value: 'request', label: 'Request' },
  { value: 'pending', label: 'Pending' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'all', label: 'All' },
];

const STAGE = {
  request: { label: 'Request', tone: 'neutral' },
  pending: { label: 'Pending', tone: 'warning' },
  approved: { label: 'Approved', tone: 'success' },
  rejected: { label: 'Rejected', tone: 'danger' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
};

/** The other corrections Empora files beside time requests, by name. */
const KIND = {
  missed_punch: 'Time request',
  wfh: 'Work from home',
  on_duty: 'On duty elsewhere',
  half_day: 'Half day',
  shift_change: 'Shift change',
};
const KIND_OPTS = Object.entries(KIND).map(([value, label]) => ({ value, label }));

const PAGE_SIZES = ['10', '20', '50', '100'];
const CAL_KEY = 'hj-filter-calendar';
const EMPTY = { from: null, to: null, employeeId: null, kind: null, branchId: null, orgUnitId: null };

function readCalendar() {
  try {
    return window.localStorage.getItem(CAL_KEY) === 'ad' ? 'ad' : 'bs';
  } catch {
    return 'bs';
  }
}

function bsIso(ad) {
  const b = ad ? safe(ad) : null;
  return b ? formatBs(b) : '';
}

function stampNpt(iso) {
  const at = splitNpt(iso);
  return at ? `${bsIso(at.date)} (${at.date}) ${at.time}` : '';
}

function Status({ r }) {
  const st = STAGE[r.stage] ?? STAGE[r.status] ?? { label: r.status, tone: 'neutral' };
  const tip = stepText(r);
  const badge = <StatusBadge tone={st.tone} label={st.label} />;
  return tip ? (
    <Tooltip label={`${tip}: approved at level ${r.step}, waiting for level ${r.step + 1}`}>
      <span>{badge}</span>
    </Tooltip>
  ) : (
    badge
  );
}

/** Two lines: the main value, and a quieter one under it. */
function Two({ top, bottom, mono }) {
  return (
    <>
      <Text size="sm" className={mono ? 'num' : undefined}>
        {top || '-'}
      </Text>
      {bottom ? (
        <Text size="xs" c="dimmed" className={mono ? 'num' : undefined}>
          {bottom}
        </Text>
      ) : null}
    </>
  );
}

const deviceIn = (l) => (l ? clockText(l.device_in) : '');
const deviceOut = (l) => (l ? clockText(l.device_out, l.device_out_next_day) : '');

export default function TimeRequestsPage() {
  const [tab, setTab] = useState('request');
  const [calendar, setCalendar] = useState(readCalendar);
  const [draft, setDraft] = useState(EMPTY);
  const [from] = useDebouncedValue(draft.from, 350);
  const [to] = useDebouncedValue(draft.to, 350);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState('20');
  const [goTo, setGoTo] = useState('');
  const [openRow, setOpenRow] = useState(null);
  const [assign, setAssign] = useState(false);
  const [downloading, setDownloading] = useState(false);

  const branches = useQuery(() => settingsApi.branches(), []);
  const units = useQuery(() => settingsApi.orgUnits(), []);

  // RigoHR's dates are the day the request was made ("Request on").
  const query = useMemo(
    () => ({
      scope: 'all',
      stage: tab,
      ...(from ? { requestedFrom: from } : {}),
      ...(to ? { requestedTo: to } : {}),
      ...(draft.employeeId ? { employeeId: draft.employeeId } : {}),
      ...(draft.kind ? { kind: draft.kind } : {}),
      ...(draft.branchId ? { branchId: draft.branchId } : {}),
      ...(draft.orgUnitId ? { orgUnitId: draft.orgUnitId } : {}),
    }),
    [tab, from, to, draft.employeeId, draft.kind, draft.branchId, draft.orgUnitId],
  );
  const list = useQuery(() => regApi.page({ ...query, page, pageSize: Number(size) }), [query, page, size]);
  const rows = useMemo(() => requestRows(list.data?.requests), [list.data]);
  const total = list.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / Number(size)));

  useEffect(() => {
    setPage(1);
  }, [query, size]);

  const setCal = (c) => {
    setCalendar(c);
    try {
      window.localStorage.setItem(CAL_KEY, c);
    } catch {
      /* storage blocked: the choice lasts for this visit */
    }
  };
  const download = async () => {
    setDownloading(true);
    try {
      await regApi.csv(query, `time-requests-${tab}-${todayNpt()}.csv`);
    } catch (e) {
      toast.err(e);
    } finally {
      setDownloading(false);
    }
  };

  const branchOpts = (branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }));
  const unitOpts = (units.data?.orgUnits ?? [])
    .filter((u) => u.kind === 'department')
    .map((u) => ({ value: u.id, label: u.name_en }))
    .sort((a, b) => a.label.localeCompare(b.label));

  return (
    <Stack gap="md">
      <PageHeader
        title="Time requests"
        actions={
          <>
            <Button variant="default" leftSection={<IconPlus size={16} stroke={1.7} />} onClick={() => setAssign(true)}>
              Assign time
            </Button>
            <Tooltip label="Download these requests (CSV)">
              <ActionIcon variant="default" size={36} onClick={download} loading={downloading} aria-label="Download these requests as CSV">
                <IconFileDownload size={18} stroke={1.6} />
              </ActionIcon>
            </Tooltip>
          </>
        }
      />

      <Tabs value={tab} onChange={(v) => v && setTab(v)}>
        <Tabs.List>
          {TABS.map((t) => (
            <Tabs.Tab key={t.value} value={t.value}>
              {t.label}
            </Tabs.Tab>
          ))}
        </Tabs.List>
      </Tabs>

      <Group gap="xs" wrap="wrap" align="flex-end" className="hj-filter-bar" style={{ rowGap: 8 }}>
        <fieldset className="hj-fieldset">
          <legend>Request on</legend>
          <Group gap={0} wrap="nowrap" className="hj-date-range">
            <DateField
              value={draft.from}
              onChange={(v) => setDraft((d) => ({ ...d, from: v }))}
              calendar={calendar}
              display="iso"
              placeholder="yyyy-mm-dd"
              aria-label="Requested from"
              maxDate={draft.to ?? undefined}
              w={146}
            />
            <DateField
              value={draft.to}
              onChange={(v) => setDraft((d) => ({ ...d, to: v }))}
              calendar={calendar}
              display="iso"
              placeholder="yyyy-mm-dd"
              aria-label="Requested to"
              minDate={draft.from ?? undefined}
              w={146}
            />
            <Tooltip
              label={calendar === 'bs' ? 'Nepali calendar (BS). Switch to English (AD)' : 'English calendar (AD). Switch to Nepali (BS)'}
            >
              <Button
                variant="default"
                px={10}
                onClick={() => setCal(calendar === 'bs' ? 'ad' : 'bs')}
                aria-label={
                  calendar === 'bs'
                    ? 'BS: dates are in the Nepali calendar; switch to English (AD)'
                    : 'AD: dates are in the English calendar; switch to Nepali (BS)'
                }
                className="mono"
              >
                {calendar === 'bs' ? 'BS' : 'AD'}
              </Button>
            </Tooltip>
          </Group>
        </fieldset>
        <EmployeePicker
          value={draft.employeeId}
          onChange={(v) => setDraft((d) => ({ ...d, employeeId: v }))}
          label="Employee"
          placeholder="Anyone"
          status="all"
          clearable
          style={{ flex: '1.3 1 190px', minWidth: 170 }}
        />
        <Select
          value={draft.branchId}
          onChange={(v) => setDraft((d) => ({ ...d, branchId: v }))}
          data={branchOpts}
          label="Branch"
          placeholder="All branches"
          leftSection={<IconBuilding size={15} stroke={1.6} />}
          clearable
          searchable
          style={{ flex: '1 1 150px', minWidth: 140 }}
        />
        <Select
          value={draft.orgUnitId}
          onChange={(v) => setDraft((d) => ({ ...d, orgUnitId: v }))}
          data={unitOpts}
          label="Department"
          placeholder="All departments"
          leftSection={<IconLayoutGrid size={15} stroke={1.6} />}
          clearable
          searchable
          style={{ flex: '1 1 160px', minWidth: 150 }}
        />
        <Select
          value={draft.kind}
          onChange={(v) => setDraft((d) => ({ ...d, kind: v }))}
          data={KIND_OPTS}
          label="Request type"
          placeholder="All types"
          clearable
          style={{ flex: '1 1 150px', minWidth: 140 }}
        />
      </Group>

      <DataTable
        rows={rows}
        rowKey={(r) => r.rowKey}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        onRowClick={(r) => setOpenRow(r)}
        rowLabel={(r) => `Open ${r.name_en}'s request for ${fmtDateShort(r.forDate)}`}
        emptyTitle={`No ${tab === 'all' ? '' : `${TABS.find((t) => t.value === tab)?.label.toLowerCase()} `}time requests`}
        emptyHint="Change the dates or the other filters."
        minWidth={1180}
        columns={[
          { key: 'emp', header: 'Employee name', render: (r) => <Two top={r.name_en} bottom={r.emp_code} /> },
          {
            key: 'on',
            header: 'Request on',
            nowrap: true,
            render: (r) => (
              <Text size="sm" className="num">
                {nptDateOf(r.created_at) ?? ''}
              </Text>
            ),
          },
          {
            key: 'place',
            header: 'Branch / Department',
            render: (r) => <Two top={r.branch_name} bottom={r.department_name} />,
          },
          {
            key: 'for',
            header: 'Requested for',
            nowrap: true,
            render: (r) => <Two top={bsIso(r.forDate) || r.forDate} bottom={r.forDate} mono />,
          },
          { key: 'by', header: 'Initiated By', render: (r) => <Text size="sm">{initiatedLabel(r.initiated_by)}</Text> },
          {
            key: 'device',
            header: 'Device in / out',
            nowrap: true,
            render: (r) =>
              r.line ? <Two top={deviceIn(r.line) || '-'} bottom={deviceOut(r.line) || '-'} mono /> : <Text size="sm">-</Text>,
          },
          {
            key: 'asked',
            header: 'Requested in / out',
            nowrap: true,
            render: (r) =>
              r.line ? (
                <Two top={lineClock(r.line, 'in') || '-'} bottom={lineClock(r.line, 'out') || '-'} mono />
              ) : (
                <Text size="sm">{KIND[r.kind] ?? r.kind}</Text>
              ),
          },
          { key: 'status', header: 'Status', render: (r) => <Status r={r} /> },
          {
            key: 'open',
            header: '',
            label: 'Details',
            align: 'right',
            render: (r) => (
              <Tooltip label="Details">
                <ActionIcon variant="default" onClick={() => setOpenRow(r)} aria-label={`Details of ${r.name_en}'s request`}>
                  <IconListDetails size={16} stroke={1.6} />
                </ActionIcon>
              </Tooltip>
            ),
          },
        ]}
      />

      {total > 0 ? (
        <Group justify="space-between" wrap="wrap" gap="sm">
          <Text size="sm" c="dimmed" className="num">
            {(page - 1) * Number(size) + 1}–{Math.min(page * Number(size), total)} of {total} requests
          </Text>
          <Group gap="sm" wrap="wrap">
            <Pagination value={page} onChange={setPage} total={pages} size="sm" siblings={1} boundaries={1} {...pagerLabels(page)} />
            <Select
              value={size}
              onChange={(v) => v && setSize(v)}
              data={PAGE_SIZES.map((v) => ({ value: v, label: `${v} / page` }))}
              allowDeselect={false}
              aria-label="Rows per page"
              size="sm"
              w={120}
            />
            <Group gap={6} wrap="nowrap">
              <Text size="sm" c="dimmed">
                Go to
              </Text>
              <NumberInput
                value={goTo}
                onChange={setGoTo}
                min={1}
                max={pages}
                size="sm"
                w={72}
                hideControls
                aria-label="Go to page"
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && goTo) {
                    setPage(Math.min(pages, Math.max(1, Number(goTo))));
                    setGoTo('');
                  }
                }}
              />
            </Group>
          </Group>
        </Group>
      ) : null}

      <RequestDetails row={openRow} onClose={() => setOpenRow(null)} onChanged={list.reload} />

      <Modal opened={assign} onClose={() => setAssign(false)} title="Assign time" size="lg">
        <AssignTimeForm
          onCancel={() => setAssign(false)}
          onDone={async () => {
            setAssign(false);
            await list.reload();
          }}
        />
      </Modal>
    </Stack>
  );
}

/** The "Time Request" window: who, each day against the device record, one card per approval level, the flow. */
function RequestDetails({ row, onClose, onChanged }) {
  const [cancelling, setCancelling] = useState(false);
  const wf = useQuery(
    () => (row?.workflow_instance_id ? workflowApi.detail(row.workflow_instance_id) : Promise.resolve(null)),
    [row?.workflow_instance_id],
    { enabled: !!row },
  );
  if (!row) return <Modal opened={false} onClose={onClose} />;
  const steps = wf.data?.instance?.steps ?? [];
  const actions = wf.data?.actions ?? [];
  const lines = row.lines ?? [];
  return (
    <Modal opened={!!row} onClose={onClose} title="Time request" size="lg">
      <Stack gap="md">
        <Paper withBorder p="md" radius="md">
          <Group justify="space-between" align="flex-start" wrap="nowrap">
            <Group gap="sm" wrap="nowrap">
              <PersonAvatar id={row.employee_id} name={row.name_en} size={44} />
              <div>
                <Anchor component={Link} to={`/employees/${row.employee_id}`} fw={600} size="sm">
                  {row.name_en}
                </Anchor>
                <Text size="xs" c="dimmed">
                  {[row.emp_code, row.designation].filter(Boolean).join(' · ')}
                </Text>
                <Text size="xs" c="dimmed">
                  {[row.branch_name, row.department_name].filter(Boolean).join(', ')}
                </Text>
              </div>
            </Group>
            <Status r={row} />
          </Group>
        </Paper>

        <div>
          <Text fw={600} size="sm" mb={6}>
            Request
          </Text>
          <Paper withBorder p="md" radius="md">
            <Stack gap={10}>
              <Field label="Request type">{KIND[row.kind] ?? row.kind}</Field>
              {lines.length ? (
                <Table.ScrollContainer minWidth={460}>
                  <Table fz="sm" verticalSpacing={6} withRowBorders>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th>Date</Table.Th>
                        <Table.Th>Device in</Table.Th>
                        <Table.Th>Requested in</Table.Th>
                        <Table.Th>Device out</Table.Th>
                        <Table.Th>Requested out</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {lines.map((l) => (
                        <Table.Tr key={l.local_date}>
                          <Table.Td className="num">
                            {bsIso(l.local_date)}
                            <Text size="xs" c="dimmed" className="num">
                              {l.local_date}
                            </Text>
                          </Table.Td>
                          <Table.Td className="num">{deviceIn(l) || '-'}</Table.Td>
                          <Table.Td className="num">
                            {lineClock(l, 'in') || '-'}
                            {l.in_note ? (
                              <Text size="xs" c="dimmed">
                                {l.in_note}
                              </Text>
                            ) : null}
                          </Table.Td>
                          <Table.Td className="num">{deviceOut(l) || '-'}</Table.Td>
                          <Table.Td className="num">
                            {lineClock(l, 'out') || '-'}
                            {l.out_note ? (
                              <Text size="xs" c="dimmed">
                                {l.out_note}
                              </Text>
                            ) : null}
                          </Table.Td>
                        </Table.Tr>
                      ))}
                    </Table.Tbody>
                  </Table>
                </Table.ScrollContainer>
              ) : (
                <Field label="Date">
                  <span className="num">
                    {bsIso(row.local_date)} ({row.local_date})
                  </span>
                </Field>
              )}
              <Field label="Reason">{row.reason || '-'}</Field>
              <Field label="Initiated By">
                {initiatedLabel(row.initiated_by)}
                {row.initiated_by !== 'self' && row.created_by_name ? ` (${row.created_by_name})` : ''}
              </Field>
              <Field label="Requested on">
                <span className="num">{stampNpt(row.created_at)}</span>
              </Field>
            </Stack>
          </Paper>
        </div>

        {row.initiated_by === 'admin' ? (
          <Text size="sm" c="dimmed">
            Assigned by HR: approved at once, without the approval chain.
          </Text>
        ) : null}

        {actions.length ? (
          <div>
            <Text fw={600} size="sm" mb={6}>
              Approval
            </Text>
            <Stack gap="xs">
              {actions.map((a, i) => (
                <Paper key={`${a.step}-${i}`} withBorder p="sm" radius="md">
                  <Group justify="space-between" align="flex-start" wrap="nowrap">
                    <div>
                      <Text size="xs" c="dimmed">
                        Level {a.step + 1}
                        {steps.length > 1 ? ` of ${steps.length}` : ''}
                      </Text>
                      <Text size="sm" fw={500}>
                        {a.actor_name || 'Approver'}
                        {a.on_behalf_of ? ' (on behalf of the approver)' : ''}
                      </Text>
                      {a.reason ? (
                        <Text size="sm" c="dimmed" mt={2}>
                          Note: {a.reason}
                        </Text>
                      ) : null}
                    </div>
                    <Stack gap={2} align="flex-end">
                      <StatusBadge status={a.decision === 'approve' ? 'approved' : a.decision === 'reject' ? 'rejected' : a.decision} />
                      <Text size="xs" c="dimmed" className="num">
                        {stampNpt(a.acted_at)}
                      </Text>
                    </Stack>
                  </Group>
                </Paper>
              ))}
            </Stack>
          </div>
        ) : null}

        {row.workflow_instance_id ? (
          <div>
            <Text fw={600} size="sm" mb={6}>
              Approval flow
            </Text>
            <ApprovalChainPreview objectType="regularisation_request" employeeId={row.employee_id} />
          </div>
        ) : null}

        <Group justify="space-between">
          {row.status === 'pending' ? (
            <Button variant="subtle" color="red" onClick={() => setCancelling(true)}>
              Cancel request
            </Button>
          ) : (
            <span />
          )}
          <Button variant="default" onClick={onClose}>
            Close
          </Button>
        </Group>
      </Stack>
      <ConfirmDialog
        opened={cancelling}
        onClose={() => setCancelling(false)}
        title="Cancel this request?"
        confirmLabel="Cancel request"
        message={`${row.name_en}'s request will be withdrawn from approval. Nothing is changed in their attendance.`}
        onConfirm={async () => {
          try {
            await regApi.cancel(row.id);
            toast.ok('Request cancelled.');
            onClose();
            await onChanged();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
    </Modal>
  );
}

function Field({ label, children }) {
  return (
    <Group gap="md" align="flex-start" wrap="nowrap">
      <Text size="sm" c="dimmed" w={120} style={{ flexShrink: 0 }}>
        {label}
      </Text>
      <Text size="sm" component="div" style={{ minWidth: 0 }}>
        {children}
      </Text>
    </Group>
  );
}
