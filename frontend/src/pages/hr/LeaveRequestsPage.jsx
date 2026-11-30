import {
  ActionIcon,
  Anchor,
  Badge,
  Button,
  Group,
  Modal,
  NumberInput,
  Pagination,
  Paper,
  Select,
  Stack,
  Tabs,
  Text,
  Tooltip,
  UnstyledButton,
} from '@mantine/core';
import {
  IconArrowsSort,
  IconBuilding,
  IconChevronDown,
  IconChevronRight,
  IconChevronUp,
  IconFileDownload,
  IconLayoutGrid,
  IconListDetails,
  IconPlus,
  IconTransfer,
} from '@tabler/icons-react';
import { useDebouncedValue } from '@mantine/hooks';
import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { leave as leaveApi, settings as settingsApi, workflow as workflowApi } from '../../api';
import { flows as flowsApi } from '../../api/flows';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { PageHeader } from '../../components/PageHeader';
import { PersonAvatar } from '../../components/people/PersonAvatar';
import { CategoryBadge, StatusBadge } from '../../components/StatusBadge';
import { safe } from '../../lib/bs';
import { formatBs } from '@/lib/bs-calendar';
import { fmtDateShort, nptDateOf, splitNpt, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { LeaveApplyForm } from '../employee/LeavePage';
import { pagerLabels } from '../../lib/table';

/**
 * Leave & Time › Leave Requests (RigoHR's /hr/leavetime/requests/leave, kept field for field): tabs Request (nobody
 * has acted yet), Pending (a first level has approved, a later one has not), Approved, Rejected and All; a filter bar
 * with start and end dates (in the Nepali or the English calendar, switched by the button beside them), employee,
 * leave type, branch and department, applied as they change (dates after a short pause, so picking a start and an end
 * date sends one query); a table whose headers sort it (Employee name, Request on,
 * Branch / Department, Leave name with Deduct on compensatory leave, Start and End date in BS with AD under them,
 * Leave duration, Hours for hourly leave, Status and a details button); pages of 20 with a page-size choice and
 * go-to-page; Assign Leave and Download at the top. The details window shows the request, one card per approval
 * level and the approval flow.
 */

const TABS = [
  { value: 'request', label: 'Request' },
  { value: 'pending', label: 'Pending' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'cancelled', label: 'Cancelled' },
  { value: 'all', label: 'All' },
];

/** Status words as RigoHR shows them; "Request" and "Pending" are both still in approval. */
const STAGE = {
  request: { label: 'Request', tone: 'neutral' },
  pending: { label: 'Pending', tone: 'warning' },
  approved: { label: 'Approved', tone: 'success' },
  rejected: { label: 'Rejected', tone: 'danger' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
};

const PAGE_SIZES = ['10', '20', '50', '100'];
const CAL_KEY = 'hj-filter-calendar';
const EMPTY = { from: null, to: null, employeeId: null, typeId: null, branchId: null, orgUnitId: null };

function readCalendar() {
  try {
    return window.localStorage.getItem(CAL_KEY) === 'ad' ? 'ad' : 'bs';
  } catch {
    return 'bs';
  }
}

/** yyyy-mm-dd in the Nepali calendar ('' outside the table). */
export function bsIso(ad) {
  const b = ad ? safe(ad) : null;
  return b ? formatBs(b) : '';
}

/** Leave duration as RigoHR writes it: "1 day", "1/2 day", "0.125 day", "3 days". */
export function durationLabel(days, halfDay) {
  if (halfDay) return '1/2 day';
  const n = Number(days ?? 0);
  const text = String(Number(n.toFixed(3)));
  return n <= 1 ? `${text} day` : `${text} days`;
}

/** Hourly leave as "01:00 hrs"; "-" for day leave. */
export function hoursLabel(hours) {
  if (hours === null || hours === undefined || hours === '') return '-';
  const min = Math.round(Number(hours) * 60);
  return `${String(Math.floor(min / 60)).padStart(2, '0')}:${String(min % 60).padStart(2, '0')} hrs`;
}

/** The day a request was made, in Nepal time, as yyyy-mm-dd (AD, as RigoHR's "Request on" column). */
function requestedOn(iso) {
  return nptDateOf(iso) ?? '';
}

function stampNpt(iso) {
  const at = splitNpt(iso);
  return at ? `${bsIso(at.date)} (${at.date}) ${at.time}` : '';
}

/** Add on a claim for compensatory leave earned, Deduct on compensatory leave being taken (RigoHR's tags). */
export function compTag(r) {
  if (r.kind === 'add') return 'Add';
  return r.type_code === 'SUBSTITUTE' ? 'Deduct' : null;
}

function Status({ r }) {
  const st = STAGE[r.stage] ?? STAGE[r.status] ?? { label: r.status, tone: 'neutral' };
  const tip = r.stage === 'pending' ? `Approved at level ${r.step}; waiting for level ${r.step + 1}` : null;
  const badge = <StatusBadge tone={st.tone} label={st.label} />;
  return tip ? (
    <Tooltip label={tip}>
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

function SortHeader({ label, col, sort, onSort }) {
  const active = sort.col === col;
  const Icon = !active ? IconArrowsSort : sort.dir === 'asc' ? IconChevronUp : IconChevronDown;
  return (
    <UnstyledButton
      onClick={() => onSort(col)}
      aria-label={`Sort by ${label}${active ? (sort.dir === 'asc' ? ', ascending' : ', descending') : ''}`}
      style={{ display: 'inline-flex', alignItems: 'center', gap: 4, font: 'inherit', fontWeight: 600 }}
    >
      {label}
      <Icon size={13} stroke={1.8} style={{ color: active ? 'inherit' : 'var(--hj-text-3)' }} aria-hidden />
    </UnstyledButton>
  );
}

export default function LeaveRequestsPage() {
  const [tab, setTab] = useState('request');
  const [calendar, setCalendar] = useState(readCalendar);
  const [draft, setDraft] = useState(EMPTY);
  // Choices apply at once; dates wait a moment, so picking both ends of a range loads the list once.
  const [from] = useDebouncedValue(draft.from, 350);
  const [to] = useDebouncedValue(draft.to, 350);
  const [sort, setSort] = useState({ col: null, dir: 'desc' });
  const [page, setPage] = useState(1);
  const [size, setSize] = useState('20');
  const [goTo, setGoTo] = useState('');
  const [openRow, setOpenRow] = useState(null);
  const [assign, setAssign] = useState(false);
  const [popup, setPopup] = useState(false); // the Sandwich Policy popup is open over Assign Leave
  const [downloading, setDownloading] = useState(false);

  const types = useQuery(() => leaveApi.types(), []);
  const branches = useQuery(() => settingsApi.branches(), []);
  const units = useQuery(() => settingsApi.orgUnits(), []);

  const query = useMemo(
    () => ({
      scope: 'all',
      stage: tab,
      ...(from ? { from } : {}),
      ...(to ? { to } : {}),
      ...(draft.employeeId ? { employeeId: draft.employeeId } : {}),
      ...(draft.typeId ? { typeId: draft.typeId } : {}),
      ...(draft.branchId ? { branchId: draft.branchId } : {}),
      ...(draft.orgUnitId ? { orgUnitId: draft.orgUnitId } : {}),
      ...(sort.col ? { sort: sort.col, dir: sort.dir } : {}),
    }),
    [tab, from, to, draft.employeeId, draft.typeId, draft.branchId, draft.orgUnitId, sort],
  );
  const list = useQuery(() => leaveApi.requestsPage({ ...query, page, pageSize: Number(size) }), [query, page, size]);
  const rows = list.data?.requests ?? [];
  const total = list.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / Number(size)));

  // A new tab, filter, sort or page size starts again at page 1.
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
  const onSort = (col) => setSort((s) => (s.col === col ? { col, dir: s.dir === 'asc' ? 'desc' : 'asc' } : { col, dir: 'asc' }));
  const download = async () => {
    setDownloading(true);
    try {
      await leaveApi.requestsCsv(query, `leave-requests-${tab}-${todayNpt()}.csv`);
    } catch (e) {
      toast.err(e);
    } finally {
      setDownloading(false);
    }
  };

  const typeOpts = (types.data?.types ?? []).map((t) => ({ value: t.id, label: `${t.name_en} (${t.code})` }));
  const branchOpts = (branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }));
  const unitOpts = (units.data?.orgUnits ?? [])
    .filter((u) => u.kind === 'department')
    .map((u) => ({ value: u.id, label: u.name_en }))
    .sort((a, b) => a.label.localeCompare(b.label));
  const h = (label, col) => <SortHeader label={label} col={col} sort={sort} onSort={onSort} />;

  return (
    <Stack gap="md">
      <PageHeader
        title="Leave requests"
        actions={
          <>
            <Button variant="default" leftSection={<IconPlus size={16} stroke={1.7} />} onClick={() => setAssign(true)}>
              Assign leave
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

      {/* Filters carry visible labels (UX-005: a placeholder disappears once a value is chosen). */}
      <Group gap="xs" wrap="wrap" align="flex-end" className="hj-filter-bar" style={{ rowGap: 8 }}>
        <fieldset className="hj-fieldset">
          <legend>Dates</legend>
          <Group gap={0} wrap="nowrap" className="hj-date-range">
            <DateField
              value={draft.from}
              onChange={(v) => setDraft((d) => ({ ...d, from: v }))}
              calendar={calendar}
              display="iso"
              placeholder="yyyy-mm-dd"
              aria-label="Start date"
              maxDate={draft.to ?? undefined}
              w={146}
            />
            <DateField
              value={draft.to}
              onChange={(v) => setDraft((d) => ({ ...d, to: v }))}
              calendar={calendar}
              display="iso"
              placeholder="yyyy-mm-dd"
              aria-label="End date"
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
          value={draft.typeId}
          onChange={(v) => setDraft((d) => ({ ...d, typeId: v }))}
          data={typeOpts}
          label="Leave type"
          placeholder="All leave types"
          leftSection={<IconTransfer size={15} stroke={1.6} />}
          clearable
          searchable
          style={{ flex: '1 1 160px', minWidth: 150 }}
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
      </Group>

      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        onRowClick={(r) => setOpenRow(r)}
        rowLabel={(r) => `Open ${r.name_en}'s ${r.type_name.toLowerCase()} request`}
        emptyTitle={`No ${tab === 'all' ? '' : `${TABS.find((t) => t.value === tab)?.label.toLowerCase()} `}leave requests`}
        emptyHint="Change the dates or the other filters."
        minWidth={1180}
        columns={[
          {
            key: 'emp',
            header: h('Employee name', 'employee'),
            label: 'Employee name',
            render: (r) => <Two top={r.name_en} bottom={r.emp_code} />,
          },
          {
            key: 'on',
            header: h('Request on', 'requested'),
            label: 'Request on',
            nowrap: true,
            render: (r) => (
              <Text size="sm" className="num">
                {requestedOn(r.created_at)}
              </Text>
            ),
          },
          {
            key: 'place',
            header: h('Branch / Department', 'branch'),
            label: 'Branch / Department',
            render: (r) => <Two top={r.branch_name} bottom={r.department_name} />,
          },
          {
            key: 'leave',
            header: h('Leave name', 'leave'),
            label: 'Leave name',
            render: (r) => (
              <>
                <Text size="sm">{r.type_name}</Text>
                {compTag(r) ? <CategoryBadge size="xs">{compTag(r)}</CategoryBadge> : null}
              </>
            ),
          },
          {
            key: 'start',
            header: h('Start date', 'start'),
            label: 'Start date',
            nowrap: true,
            render: (r) => <Two top={bsIso(r.from_date) || r.from_date} bottom={r.from_date} mono />,
          },
          {
            key: 'end',
            header: h('End date', 'end'),
            label: 'End date',
            nowrap: true,
            render: (r) => <Two top={bsIso(r.to_date) || r.to_date} bottom={r.to_date} mono />,
          },
          {
            key: 'dur',
            header: h('Leave duration', 'duration'),
            label: 'Leave duration',
            nowrap: true,
            render: (r) => <Text size="sm">{durationLabel(r.days_requested, r.half_day)}</Text>,
          },
          {
            key: 'hours',
            header: h('Hours', 'hours'),
            label: 'Hours',
            nowrap: true,
            render: (r) => (
              <Text size="sm" className="num">
                {hoursLabel(r.hours)}
              </Text>
            ),
          },
          { key: 'status', header: h('Status', 'status'), label: 'Status', render: (r) => <Status r={r} /> },
          {
            key: 'open',
            header: '',
            label: 'Details',
            align: 'right',
            render: (r) => (
              <Tooltip label="Details">
                <ActionIcon
                  variant="default"
                  onClick={() => setOpenRow(r)}
                  aria-label={`Details of ${r.name_en}'s ${r.type_name.toLowerCase()}`}
                >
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
            {(page - 1) * Number(size) + 1}–{Math.min(page * Number(size), total)} of {total}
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

      <Modal opened={assign} onClose={() => setAssign(false)} closeOnEscape={!popup} title="Assign leave" size="lg">
        <AssignLeave
          onPopup={setPopup}
          onCancel={() => setAssign(false)}
          branchName={(id) => (branches.data?.branches ?? []).find((b) => b.id === id)?.name_en}
          unitName={(id) => (units.data?.orgUnits ?? []).find((u) => u.id === id)?.name_en}
          onDone={async () => {
            setAssign(false);
            await list.reload();
          }}
        />
      </Modal>
    </Stack>
  );
}

/**
 * Assign Leave: pick the employee, then the same form employees use, filed on their behalf. "Approve now" (the
 * default) approves it at once with HR as the decider; "Send for approval" follows the employee's chain (shown in the
 * form) like a proxy request.
 */
function AssignLeave({ onDone, onCancel, branchName, unitName, onPopup }) {
  const [employeeId, setEmployeeId] = useState(null);
  const [emp, setEmp] = useState(null);
  const place = emp ? [branchName(emp.branch_id), unitName(emp.org_unit_id)].filter(Boolean).join(', ') : '';
  return (
    <Stack gap="md">
      <EmployeePicker
        value={employeeId}
        onChange={(v, e) => {
          setEmployeeId(v);
          setEmp(e ?? null);
        }}
        label="Select employee"
        required
      />
      {emp ? (
        <Paper withBorder p="md" radius="md">
          <Group gap="sm" wrap="nowrap">
            <PersonAvatar id={emp.id} name={emp.name_en} size={44} />
            <div>
              <Anchor component={Link} to={`/employees/${emp.id}`} fw={600} size="md">
                {emp.name_en}
              </Anchor>
              <Text size="sm">{emp.designation || 'No designation'}</Text>
              <Text size="sm" c="dimmed">
                {place || emp.emp_code}
              </Text>
            </div>
          </Group>
        </Paper>
      ) : null}
      {employeeId ? (
        <LeaveApplyForm
          key={employeeId}
          employeeId={employeeId}
          onDone={onDone}
          onCancel={onCancel}
          onPopup={onPopup}
          submitLabel="Assign leave"
          assign
        />
      ) : (
        <Text size="sm" c="dimmed">
          Pick the employee first; their leave types, balances and approval chain follow.
        </Text>
      )}
    </Stack>
  );
}

/** The "Leave Request" window: who, the request, one card per approval level, and the approval flow. */
function RequestDetails({ row, onClose, onChanged }) {
  const [flowOpen, setFlowOpen] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const wf = useQuery(
    () => (row?.workflow_instance_id ? workflowApi.detail(row.workflow_instance_id) : Promise.resolve(null)),
    [row?.workflow_instance_id],
    { enabled: !!row },
  );
  useEffect(() => {
    setFlowOpen(false);
    setEditOpen(false);
  }, [row?.id]);
  if (!row) return <Modal opened={false} onClose={onClose} />;
  const steps = wf.data?.instance?.steps ?? [];
  const actions = wf.data?.actions ?? [];
  const sameDay = row.from_date === row.to_date;
  const hourly = row.hours !== null && row.hours !== undefined;
  return (
    <Modal opened={!!row} onClose={onClose} title="Leave request" size="lg">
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
              <Field label="Leave type">
                {row.type_name}
                {compTag(row) ? (
                  <>
                    {' '}
                    <CategoryBadge size="xs">{compTag(row)}</CategoryBadge>
                  </>
                ) : null}
              </Field>
              {row.assigned ? <Field label="Assigned">By HR, approved at once</Field> : null}
              <Field label="Leave days">
                <Group gap={6} wrap="wrap">
                  <Badge variant="default" radius="sm" className="num" style={{ textTransform: 'none' }}>
                    {bsIso(row.from_date)} ({row.from_date})
                  </Badge>
                  {sameDay ? null : (
                    <>
                      <Text size="xs" c="dimmed">
                        to
                      </Text>
                      <Badge variant="default" radius="sm" className="num" style={{ textTransform: 'none' }}>
                        {bsIso(row.to_date)} ({row.to_date})
                      </Badge>
                    </>
                  )}
                  <Badge variant="light" color="gray" radius="sm">
                    {durationLabel(row.days_requested, row.half_day).toUpperCase()}
                  </Badge>
                  {row.half_day ? (
                    <Text size="xs" c="dimmed">
                      {row.half_day === 'first_half' ? 'First half' : 'Second half'}
                    </Text>
                  ) : null}
                </Group>
              </Field>
              {hourly ? (
                <Field label="Hours">
                  <span className="num">
                    {row.from_time}–{row.to_time} ({hoursLabel(row.hours)})
                  </span>
                </Field>
              ) : null}
              {row.charged_off_days?.length ? (
                <Field label="Days off counted">
                  <span className="num">{row.charged_off_days.map((d) => `${bsIso(d)} (${d})`).join(', ')}</span>{' '}
                  <Text span size="xs" c="dimmed">
                    sandwich policy
                  </Text>
                </Field>
              ) : null}
              <Field label="Reason">{row.reason || '-'}</Field>
              {row.substitute_name ? <Field label="Substitute">{row.substitute_name}</Field> : null}
              <Field label="Requested on">
                <span className="num">{stampNpt(row.created_at)}</span>
              </Field>
              {row.attachment_key ? (
                <Field label="Document">
                  <Anchor size="sm" href={leaveApi.attachmentUrl(row.id)} target="_blank" rel="noopener noreferrer">
                    Open the attached file
                  </Anchor>
                </Field>
              ) : null}
            </Stack>
          </Paper>
        </div>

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
                      {a.override ? (
                        <Text size="xs" c="dimmed" mt={2}>
                          Decided by HR in place of the step&apos;s own approver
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

        <div>
          <UnstyledButton
            onClick={() => setFlowOpen((o) => !o)}
            aria-expanded={flowOpen}
            style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}
          >
            <Text fw={600} size="sm">
              Approval flow
            </Text>
            <IconChevronRight
              size={14}
              stroke={1.8}
              style={{ transform: flowOpen ? 'rotate(90deg)' : undefined, transition: 'transform 120ms' }}
              aria-hidden
            />
          </UnstyledButton>
          {flowOpen ? <FlowLevels employeeId={row.employee_id} /> : null}
        </div>

        <Group justify="space-between">
          <Group gap="xs">
            {row.status === 'pending' || row.status === 'approved' ? (
              <Button variant="subtle" color="red" onClick={() => setCancelling(true)}>
                Cancel leave
              </Button>
            ) : null}
            {row.status === 'approved' && row.kind !== 'add' ? (
              <Button variant="default" onClick={() => setEditOpen(true)}>
                Edit
              </Button>
            ) : null}
          </Group>
          <Button variant="default" onClick={onClose}>
            Close
          </Button>
        </Group>
      </Stack>
      <Modal opened={editOpen} onClose={() => setEditOpen(false)} title="Edit approved leave" size="lg">
        {editOpen ? (
          <LeaveApplyForm
            key={row.id}
            employeeId={row.employee_id}
            editing={row}
            submitLabel="Save changes"
            onCancel={() => setEditOpen(false)}
            onDone={async () => {
              setEditOpen(false);
              onClose();
              await onChanged();
            }}
          />
        ) : null}
      </Modal>
      <ConfirmDialog
        opened={cancelling}
        onClose={() => setCancelling(false)}
        title="Cancel leave?"
        confirmLabel="Cancel leave"
        message={`${row.name_en}'s ${row.type_name.toLowerCase()} for ${fmtDateShort(row.from_date)}${sameDay ? '' : ` to ${fmtDateShort(row.to_date)}`} will be cancelled and the days returned to their balance.`}
        onConfirm={async () => {
          try {
            await leaveApi.cancel(row.id, 'cancelled by HR');
            toast.ok('Leave cancelled.');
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

/** The approval flow this employee's leave follows: one line per level with who approves it. */
function FlowLevels({ employeeId }) {
  const q = useQuery(() => flowsApi.preview({ objectType: 'leave_request', employeeId }), [employeeId]);
  if (q.loading)
    return (
      <Text size="sm" c="dimmed" pt={8}>
        Loading the approval flow…
      </Text>
    );
  const steps = q.data?.steps ?? [];
  if (!steps.length)
    return (
      <Text size="sm" c="dimmed" pt={8}>
        No approval flow could be worked out for this employee.
      </Text>
    );
  return (
    <Stack gap={6} pt={8}>
      {steps.map((st, i) => (
        <Group key={i} gap="md" wrap="nowrap" align="flex-start">
          <Text size="sm" c="dimmed" w={120} style={{ flexShrink: 0 }}>
            Level {i + 1}
          </Text>
          <div>
            <Text size="sm">{st.approvers.length ? st.approvers.map((a) => a.name).join(' or ') : st.label}</Text>
            <Text size="xs" c="dimmed">
              {st.label}
              {st.fallback ? ' (HR, as no one else can approve)' : ''}
            </Text>
            {st.notes?.length ? (
              <Text size="xs" c="dimmed">
                {st.notes.join('. ')}
              </Text>
            ) : null}
          </div>
        </Group>
      ))}
    </Stack>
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
