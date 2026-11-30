import {
  Anchor,
  Button,
  Group,
  Modal,
  Pagination,
  Paper,
  SegmentedControl,
  Select,
  Skeleton,
  Stack,
  Text,
  Textarea,
  useMatches,
} from '@mantine/core';
import { IconCheck, IconEye, IconFilterOff, IconPaperclip, IconUserEdit, IconX } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { workflow as wfApi } from '../../api';
import { people, proofUrl } from '../../api/people';
import { useAuth } from '../../auth/AuthProvider';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/feedback';
import { StatusPill } from '../../components/StatusBadge';
import { PageHeader } from '../../components/PageHeader';
import { ChangeList } from '../../components/people/ChangeList';
import {
  ACTIONS,
  actionLabel,
  CHANGE_FILTERS,
  CHANGE_VIEWS,
  changeParams,
  changesFiltered,
  changeViewOf,
  historyParams,
  INITIATED_BY,
  initiatedLabel,
  REQUEST_STATUSES,
  requestStatus,
  requestStatusOf,
  viewTabLabel,
} from '../../lib/changeRequests';
import { dualDate, fmtAd, fmtTime, NPT_OFFSET_MIN, plural } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const PAGE_SIZE = 25;
const HISTORY_PAGE_SIZES = [25, 50, 100];
/* Filters in the URL: the tab (requests or the change history), General or Critical, the status, RigoHR's filters
 * (dates, employee, section, action, initiated by) and the page. */
const DEFAULTS = { tab: 'requests', view: 'general', status: 'pending', ...CHANGE_FILTERS, page: 1 };
const nptDate = (iso) => new Date(Date.parse(iso) + NPT_OFFSET_MIN * 60_000).toISOString().slice(0, 10);
// Requests HR raised that wait for a second HR user (empora/people/change_requests.py HR_ONLY_SECTIONS): pay, job and
// status changes, exits, disciplinary decisions and calibration overrides. The employee is not told about these.
const HR_ACTION_SECTIONS = ['salary', 'career', 'exit', 'disciplinary', 'calibration'];

function RequestCard({ r, onDone }) {
  const { user } = useAuth();
  const [revealed, setRevealed] = useState(null);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const ownRequest = r.requested_by === user?.id;
  const hrAction = HR_ACTION_SECTIONS.includes(r.section);
  const approve = async () => {
    if (!r.instance_id) return;
    setBusy(true);
    try {
      await wfApi.approve(r.instance_id);
      toast.ok(
        hrAction ? `${r.sectionLabel} for ${r.employee_name} approved and applied.` : `${r.sectionLabel} updated for ${r.employee_name}.`,
      );
      onDone();
    } catch (e) {
      toast.err(e, 'Not approved');
    } finally {
      setBusy(false);
    }
  };
  const reject = async () => {
    if (!r.instance_id || !reason.trim()) return;
    setBusy(true);
    try {
      await wfApi.reject(r.instance_id, reason.trim());
      toast.ok(
        hrAction ? 'Request declined. The HR user who raised it has been told why.' : 'Request declined. The employee has been told why.',
      );
      setRejecting(false);
      onDone();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const withdraw = async () => {
    setBusy(true);
    try {
      await people.cancelRequest(r.id);
      toast.ok('Request withdrawn. Nothing was changed.');
      onDone();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Paper withBorder p="lg">
      <Group justify="space-between" wrap="wrap" gap="sm" mb="sm">
        <div>
          <Group gap="xs">
            <Anchor component={Link} to={`/employees/${r.employee_id}`} fw={600} size="sm">
              {r.employee_name}
            </Anchor>
            <Text size="xs" c="dimmed" ff="monospace">
              {r.emp_code}
            </Text>
          </Group>
          <Group gap="xs" wrap="wrap">
            <Text size="sm">{r.sectionLabel}</Text>
            {r.summary.byHr && r.status === 'pending' ? (
              <StatusPill tone="info" size="sm">
                {hrAction ? 'Needs a second HR approval' : 'HR edit, needs second approval'}
              </StatusPill>
            ) : null}
          </Group>
          <Text size="xs" c="dimmed">
            Requested {fmtAd(nptDate(r.created_at))}
            {r.requested_by_name ? ` by ${r.requested_by_name}` : ''} · {actionLabel(r.action)} · {initiatedLabel(r.initiatedBy)}
          </Text>
        </div>
        <StatusPill tone={requestStatus(r.status).tone}>{requestStatus(r.status).label}</StatusPill>
      </Group>
      <ChangeList changes={revealed ?? r.summary.changes ?? []} />
      {r.reason ? (
        <Text size="sm" c="dimmed" mt="xs">
          “{r.reason}”
        </Text>
      ) : null}
      {r.status === 'rejected' && r.decision_reason ? (
        <Text size="sm" c="var(--hj-danger-text)" mt="xs">
          Declined: {r.decision_reason}
        </Text>
      ) : null}
      <Group justify="space-between" mt="md" wrap="wrap" gap="xs">
        <Group gap="xs">
          {r.proof_file_id ? (
            <Button
              size="xs"
              variant="default"
              component="a"
              href={proofUrl(r.id)}
              target="_blank"
              rel="noopener"
              leftSection={<IconPaperclip size={14} stroke={1.6} />}
            >
              View proof
            </Button>
          ) : null}
          {r.status === 'pending' && !revealed && ['bank', 'ids'].includes(r.section) ? (
            <Button
              size="xs"
              variant="subtle"
              leftSection={<IconEye size={14} stroke={1.6} />}
              onClick={async () => {
                try {
                  setRevealed((await people.request(r.id, true)).changes);
                } catch (e) {
                  toast.err(e);
                }
              }}
            >
              Show full numbers
            </Button>
          ) : null}
        </Group>
        {r.status === 'pending' && r.instance_id ? (
          ownRequest ? (
            <Group gap="xs">
              <Text size="xs" c="dimmed">
                You made this change; another HR person must approve it.
              </Text>
              <Button size="xs" variant="default" onClick={withdraw} loading={busy}>
                Withdraw
              </Button>
            </Group>
          ) : (
            <Group gap="xs">
              <Button
                size="xs"
                variant="default"
                color="red"
                leftSection={<IconX size={14} stroke={1.6} />}
                onClick={() => setRejecting(true)}
                disabled={busy}
              >
                Decline
              </Button>
              <Button size="xs" leftSection={<IconCheck size={14} stroke={1.6} />} onClick={approve} loading={busy}>
                Approve and apply
              </Button>
            </Group>
          )
        ) : null}
      </Group>
      <Modal opened={rejecting} onClose={() => setRejecting(false)} title="Decline this change?" centered>
        <Stack>
          <Textarea
            label="Reason"
            description={hrAction ? 'The HR user who raised it sees this.' : 'The employee sees this.'}
            required
            autosize
            minRows={2}
            value={reason}
            onChange={(e) => setReason(e.currentTarget.value)}
            data-autofocus
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setRejecting(false)}>
              Cancel
            </Button>
            <Button color="red" onClick={reject} loading={busy} disabled={!reason.trim()}>
              Decline
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Paper>
  );
}

/** RigoHR's filters: dates, employee, section, action and who started the change. */
function Filters({ f, setF, sections, dateLabel }) {
  const filtered = changesFiltered(f);
  return (
    <Group gap="sm" wrap="wrap" align="flex-end">
      <DateField
        label={dateLabel}
        value={f.from || null}
        onChange={(v) => setF({ from: v ?? '' })}
        w={{ base: 'calc(50% - 6px)', xs: 170 }}
      />
      <DateField label="To" value={f.to || null} onChange={(v) => setF({ to: v ?? '' })} w={{ base: 'calc(50% - 6px)', xs: 170 }} />
      <EmployeePicker label="Employee" value={f.employeeId || null} onChange={(v) => setF({ employeeId: v ?? '' })} status="all" />
      <Select
        label="Section"
        placeholder="All sections"
        clearable
        value={f.section || null}
        onChange={(v) => setF({ section: v ?? '' })}
        w={{ base: 'calc(50% - 6px)', xs: 180 }}
        data={sections ?? []}
      />
      <Select
        label="Action"
        placeholder="Any action"
        clearable
        value={f.action || null}
        onChange={(v) => setF({ action: v ?? '' })}
        w={{ base: 'calc(50% - 6px)', xs: 130 }}
        data={ACTIONS}
      />
      <Select
        label="Initiated by"
        placeholder="Anyone"
        clearable
        value={f.initiatedBy || null}
        onChange={(v) => setF({ initiatedBy: v ?? '' })}
        w={{ base: 'calc(50% - 6px)', xs: 130 }}
        data={INITIATED_BY}
      />
      {filtered ? (
        <Button
          variant="subtle"
          size="compact-sm"
          mb={6}
          leftSection={<IconFilterOff size={14} stroke={1.6} />}
          onClick={() => setF(CHANGE_FILTERS)}
        >
          Clear filters
        </Button>
      ) : null}
    </Group>
  );
}

function Requests({ f, setUrl, q }) {
  const total = q.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  if (q.loading && !q.data)
    return (
      <Stack>
        {[0, 1].map((i) => (
          <Skeleton key={i} h={140} radius="md" />
        ))}
      </Stack>
    );
  if (q.error) return <ErrorState error={q.error} title="Could not load the requests" onRetry={() => void q.reload()} />;
  if (!q.data?.requests.length)
    return (
      <EmptyState
        icon={<IconUserEdit size={20} stroke={1.6} />}
        title={changesFiltered(f) ? 'No requests match these filters' : f.status === 'pending' ? 'Nothing waiting' : 'No requests here'}
        hint="When employees ask to change their details, the requests appear here and in Approvals."
      />
    );
  return (
    <Stack gap="md">
      <Text size="sm" c="dimmed" className="num" aria-live="polite">
        {plural(total, 'request')}
      </Text>
      {q.data.requests.map((r) => (
        <RequestCard key={r.id} r={r} onDone={() => void q.reload()} />
      ))}
      {pages > 1 ? (
        <Pagination
          total={pages}
          value={Math.min(Number(f.page) || 1, pages)}
          onChange={(page) => setUrl({ page })}
          style={{ alignSelf: 'center' }}
          aria-label="Pages of requests"
        />
      ) : null}
    </Stack>
  );
}

/** Before and after of one recorded change. */
function Change({ r }) {
  return (
    <div>
      <Text size="sm" c="dimmed">
        {r.field}
      </Text>
      <Text size="sm">
        <Text span td={r.from ? 'line-through' : undefined} c="dimmed" size="sm">
          {r.from ?? '(empty)'}
        </Text>{' '}
        → {r.to ?? '(cleared)'}
      </Text>
    </div>
  );
}

function History({ f, setUrl, q, size, setPageSize }) {
  const params = historyParams(f, size);
  const rows = q.data?.history ?? [];
  const total = q.data?.total ?? rows.length;
  return (
    <DataTable
      rows={rows}
      rowKey={(r) => r.id}
      caption="Change history"
      loading={q.loading}
      error={q.error}
      onRetry={() => void q.reload()}
      pagination={{
        page: q.data?.page ?? params.page,
        pageSize: size,
        total,
        onChange: ({ page, pageSize: n }) => {
          if (n !== size) {
            setPageSize(n);
            setUrl({ page: 1 });
          } else setUrl({ page });
        },
      }}
      pageSizes={HISTORY_PAGE_SIZES}
      columnsId="change-history"
      exportCsv={{
        filename: `change-history-${params.view}`,
        onExport: () => people.fieldHistoryCsv(params, `change-history-${params.view}.csv`),
      }}
      emptyTitle={changesFiltered(f) ? 'No changes match these filters' : 'No changes recorded'}
      emptyHint="Every change to an employee's record, by HR or by the employee, appears here."
      columns={[
        {
          key: 'at',
          header: 'Date',
          render: (r) => (
            <div>
              <Text size="sm" className="num">
                {dualDate(nptDate(r.at)).bs}
              </Text>
              <Text size="xs" c="dimmed" className="num">
                {fmtTime(r.at)}
              </Text>
            </div>
          ),
        },
        {
          key: 'employee',
          header: 'Employee',
          render: (r) => (
            <div>
              <Anchor component={Link} to={`/employees/${r.employeeId}`} size="sm">
                {r.name}
              </Anchor>
              <Text size="xs" c="dimmed">
                {r.code}
              </Text>
            </div>
          ),
        },
        { key: 'section', header: 'Section', render: (r) => r.sectionLabel },
        { key: 'change', header: 'Change', render: (r) => <Change r={r} /> },
        { key: 'action', header: 'Action', render: (r) => actionLabel(r.action) },
        { key: 'by', header: 'Changed by', render: (r) => r.changedBy ?? '—' },
        { key: 'initiatedBy', header: 'Self or Admin', render: (r) => initiatedLabel(r.initiatedBy) },
      ]}
    />
  );
}

/**
 * HR reviews profile changes that employees asked for, and HR's own changes waiting for a second HR approval: bank or
 * ID edits, job and status changes, exits, disciplinary decisions and calibration overrides. As RigoHR's Data Change
 * Request (EV-8): General and Critical (bank, ID and HR changes), filters, paging, and the change history of every
 * employee.
 */
export default function ChangeRequestsPage() {
  const [raw, setUrl] = useUrlFilters(DEFAULTS);
  const tab = raw.tab === 'history' ? 'history' : 'requests';
  const f = { ...raw, view: changeViewOf(raw.view), status: requestStatusOf(raw.status) };
  const setF = (patch) => setUrl({ page: 1, ...patch });
  const [historySize, setHistorySize] = useState(50);
  const size = HISTORY_PAGE_SIZES.includes(historySize) ? historySize : 50;
  const reqParams = changeParams(f, PAGE_SIZE);
  const histParams = historyParams(f, size);
  const requests = useQuery(
    () => (tab === 'requests' ? people.requests(reqParams) : Promise.resolve(null)),
    [tab, JSON.stringify(reqParams)],
  );
  const history = useQuery(
    () => (tab === 'history' ? people.fieldHistory(histParams) : Promise.resolve(null)),
    [tab, JSON.stringify(histParams)],
  );
  const active = tab === 'requests' ? requests : history;
  const tabsOrientation = useMatches({ base: 'vertical', sm: 'horizontal' });
  return (
    <Stack gap="lg">
      <PageHeader
        title="Profile change requests"
        subtitle="Check each change against the proof, then approve it to update the employee's record. HR's own job, exit and disciplinary actions wait here for a second HR user."
      />
      <Group gap="sm" wrap="wrap">
        <SegmentedControl
          value={tab}
          onChange={(v) => setF({ tab: v })}
          aria-label="Requests or change history"
          data={[
            { value: 'requests', label: 'Requests' },
            { value: 'history', label: 'Change history' },
          ]}
        />
        <SegmentedControl
          value={f.view}
          onChange={(v) => setF({ view: v })}
          aria-label="General or critical changes"
          data={CHANGE_VIEWS.map((v) => ({ value: v.value, label: viewTabLabel(v.value, active.data?.counts) }))}
        />
      </Group>
      {tab === 'requests' ? (
        <SegmentedControl
          value={f.status}
          onChange={(v) => setF({ status: v })}
          orientation={tabsOrientation}
          fullWidth={tabsOrientation === 'vertical'}
          style={{ alignSelf: tabsOrientation === 'vertical' ? 'stretch' : 'flex-start' }}
          aria-label="Which requests"
          data={REQUEST_STATUSES.map((st) => {
            const n = requests.data?.statuses?.[st.value];
            return { value: st.value, label: n === undefined ? st.label : `${st.label} (${n})` };
          })}
        />
      ) : null}
      <Filters f={f} setF={setF} sections={active.data?.sections} dateLabel={tab === 'requests' ? 'Requested from' : 'Changed from'} />
      {tab === 'requests' ? (
        <Requests f={f} setUrl={setUrl} q={requests} />
      ) : (
        <History f={f} setUrl={setUrl} q={history} size={size} setPageSize={setHistorySize} />
      )}
    </Stack>
  );
}
