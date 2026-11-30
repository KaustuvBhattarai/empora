import {
  Anchor,
  Button,
  Group,
  Modal,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
  Timeline,
  useMatches,
} from '@mantine/core';
import { useLocalStorage } from '@mantine/hooks';
import { IconCheck, IconFilterOff, IconUserShare, IconX } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { leave as leaveApi, workflow as wfApi } from '../../api';
import { people } from '../../api/people';
import {
  flagLabel,
  levelState,
  noteOk,
  pendingOnText,
  requestState,
  stateTabLabel,
  TRACKER_FILTERS,
  TRACKER_STATES,
  trackerFiltered,
  trackerParams,
  trackerState,
  trackerStateOf,
} from '../../lib/approvalTracker';
import { dualDate, fmtDateShort, fmtTime, nptDateOf, plural } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { DateField } from '../BsDatePicker';
import { DataTable } from '../DataTable';
import { EmployeePicker } from '../EmployeePicker';
import { Field } from '../Kpi';
import { Drawer } from '../Panel';
import { StatusPill } from '../StatusBadge';

const PAGE_SIZES = [25, 50, 100];
const DEFAULTS = { state: 'pending', ...TRACKER_FILTERS, page: 1 };
const ACTIONS = {
  force: {
    title: 'Force approve',
    button: 'Approve',
    hint: 'Approve this level for its approver. It is recorded as your decision, with your note, in place of theirs.',
    done: 'Approved.',
  },
  reassign: {
    title: 'Change approver',
    button: 'Change approver',
    hint: 'The waiting level goes to the person you choose, who is told. The level keeps its name.',
    done: 'The approver was changed.',
  },
  cancel: {
    title: 'Cancel request',
    button: 'Cancel request',
    hint: 'The request is cancelled as if its own page did it: an approved leave gives its days back.',
    done: 'The request was cancelled.',
  },
};

function Bs({ date }) {
  if (!date) return '—';
  const d = dualDate(date);
  return (
    <div>
      <Text size="sm" className="num">
        {d.bs}
      </Text>
      <Text size="xs" c="dimmed" className="num">
        {d.ad}
      </Text>
    </div>
  );
}

function Levels({ progress }) {
  return (
    <Group gap={6} wrap="wrap">
      {(progress ?? []).map((p) => (
        <StatusPill key={p.level} tone={levelState(p.state).tone} size="sm">
          L{p.level} {levelState(p.state).label.toLowerCase()}
        </StatusPill>
      ))}
    </Group>
  );
}

function State({ row }) {
  const s = requestState(row.state);
  return (
    <Stack gap={2}>
      <StatusPill tone={s.tone}>{s.label}</StatusPill>
      {row.flags?.length ? (
        <Text size="xs" c="dimmed">
          {row.flags.map(flagLabel).join(', ')}
        </Text>
      ) : null}
    </Stack>
  );
}

/** Force approve, Change approver or Cancel: each needs a note, kept on the request and in the audit log. */
function OverrideModal({ action, row, onClose, onDone }) {
  const [note, setNote] = useState('');
  const [userId, setUserId] = useState(null);
  const [busy, setBusy] = useState(false);
  const candidates = useQuery(() => (action === 'reassign' ? wfApi.candidates() : Promise.resolve({ users: [] })), [action]);
  const spec = ACTIONS[action];
  const ready = noteOk(note) && (action !== 'reassign' || !!userId);
  const close = () => {
    setNote('');
    setUserId(null);
    onClose();
  };
  const run = async () => {
    if (!ready || !row) return;
    setBusy(true);
    try {
      if (action === 'force') await wfApi.forceApprove(row.id, note.trim());
      else if (action === 'reassign') await wfApi.reassign(row.id, userId, note.trim());
      else await wfApi.cancel(row.id, note.trim());
      toast.ok(spec.done);
      setNote('');
      setUserId(null);
      onDone();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!action && !!row} onClose={close} title={spec?.title ?? ''} size="md">
      {spec && row ? (
        <Stack gap="sm">
          <Text size="sm">
            {row.title} of {row.employee?.name ?? 'the requester'}
          </Text>
          <Text size="sm" c="dimmed">
            {spec.hint}
          </Text>
          {action === 'reassign' ? (
            <Select
              label="New approver"
              placeholder="Choose a person"
              searchable
              required
              value={userId}
              onChange={setUserId}
              data={(candidates.data?.users ?? []).map((u) => ({ value: u.id, label: u.name }))}
              nothingFoundMessage="Nobody found"
            />
          ) : null}
          <Textarea
            label="Note"
            description="Why, in a few words. Everyone who can see the request can read it."
            required
            autosize
            minRows={2}
            maxLength={500}
            value={note}
            onChange={(e) => setNote(e.currentTarget.value)}
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={close}>
              Back
            </Button>
            <Button onClick={() => void run()} loading={busy} disabled={!ready} color={action === 'cancel' ? 'red' : undefined}>
              {spec.button}
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}

/** The request, its levels and who it waits on, what was decided so far, and HR's overrides. */
function TrackerDrawer({ row, onClose, onAction }) {
  const detail = useQuery(() => (row ? wfApi.detail(row.id) : Promise.resolve(null)), [row?.id]);
  const notes = (detail.data?.instance?.routing ?? []).flatMap((x) => x.notes ?? []);
  const e = row?.employee;
  return (
    <Drawer opened={!!row} onClose={onClose} position="right" size="md" title={row ? row.title : 'Request'}>
      {row ? (
        <Stack gap="md">
          <State row={row} />
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <Field label="Employee">
              {e ? (
                <>
                  <Anchor component={Link} to={`/employees/${e.id}`} size="sm">
                    {e.name}
                  </Anchor>
                  {e.code ? ` (${e.code})` : ''}
                </>
              ) : (
                '—'
              )}
            </Field>
            <Field label="Place">{[e?.branch, e?.department].filter(Boolean).join(', ') || '—'}</Field>
            <Field label="Request">{row.typeLabel}</Field>
            <Field label="Event date">{row.eventDate ? `${dualDate(row.eventDate).bs} (${dualDate(row.eventDate).ad})` : '—'}</Field>
            <Field label="Requested on">
              {row.requestedAt ? `${dualDate(nptDateOf(row.requestedAt)).bs} at ${fmtTime(row.requestedAt)}` : '—'}
            </Field>
            <Field label="Pending on">{pendingOnText(row)}</Field>
          </SimpleGrid>
          {row.summary?.reason ? <Field label="Reason given">{row.summary.reason}</Field> : null}
          <Field label="Levels">
            <Stack gap={4} mt={4}>
              {row.progress.map((p) => (
                <Group key={p.level} gap="xs" wrap="nowrap">
                  <Text size="sm" w={28} c="dimmed">
                    L{p.level}
                  </Text>
                  <Text size="sm" style={{ flex: 1 }}>
                    {p.label}
                  </Text>
                  <StatusPill tone={levelState(p.state).tone} size="sm">
                    {levelState(p.state).label}
                  </StatusPill>
                </Group>
              ))}
            </Stack>
          </Field>
          {detail.data?.actions?.length ? (
            <Timeline bulletSize={14} lineWidth={2} active={detail.data.actions.length}>
              {detail.data.actions.map((a, i) => (
                <Timeline.Item
                  key={i}
                  title={`${a.decision === 'approve' ? 'Approved' : 'Rejected'} by ${a.actor_name}${a.override ? ' (override)' : ''}`}
                >
                  <Text size="xs" c="dimmed">
                    Level {a.step + 1}, {fmtDateShort(a.acted_at)} at {fmtTime(a.acted_at)}
                  </Text>
                  {a.reason ? <Text size="xs">“{a.reason}”</Text> : null}
                </Timeline.Item>
              ))}
            </Timeline>
          ) : null}
          {notes.length ? (
            <Field label="Notes">
              <Stack gap={2} mt={4}>
                {notes.map((n, i) => (
                  <Text key={i} size="xs">
                    {n}
                  </Text>
                ))}
              </Stack>
            </Field>
          ) : null}
          {row.canForce || row.canReassign || row.canCancel ? (
            <Group gap="xs">
              {row.canForce ? (
                <Button leftSection={<IconCheck size={16} stroke={1.6} />} onClick={() => onAction('force')}>
                  Force approve
                </Button>
              ) : null}
              {row.canReassign ? (
                <Button variant="default" leftSection={<IconUserShare size={16} stroke={1.6} />} onClick={() => onAction('reassign')}>
                  Change approver
                </Button>
              ) : null}
              {row.canCancel ? (
                <Button variant="default" color="red" leftSection={<IconX size={16} stroke={1.6} />} onClick={() => onAction('cancel')}>
                  Cancel request
                </Button>
              ) : null}
            </Group>
          ) : null}
        </Stack>
      ) : null}
    </Drawer>
  );
}

/**
 * Approvals › Tracker (EV-7), as RigoHR's Approval Tracker: every request of every employee by state (pending, waiting
 * additional approval, approval overdue, event crossed, approved, rejected or cancelled), filtered by request date,
 * employee, request type, leave type, branch and department, with HR's Force approve, Change approver and Cancel.
 */
export function ApprovalTracker() {
  const [raw, setUrl] = useUrlFilters(DEFAULTS);
  const state = trackerStateOf(raw.state);
  const f = { ...raw, state };
  const setF = (patch) => setUrl({ page: 1, ...patch });
  const [pageSize, setPageSize] = useLocalStorage({ key: 'hj-tracker-page-size', defaultValue: 50 });
  const size = PAGE_SIZES.includes(Number(pageSize)) ? Number(pageSize) : 50;
  const params = trackerParams(f, size);
  const q = useQuery(() => wfApi.tracker(params), [JSON.stringify(params)]);
  const structure = useQuery(() => people.structure(), []);
  const leaveTypes = useQuery(() => leaveApi.types(), []);
  const tabsOrientation = useMatches({ base: 'vertical', sm: 'horizontal' });
  const [openId, setOpenId] = useState(null);
  const [action, setAction] = useState(null);
  const rows = q.data?.requests ?? [];
  const open = rows.find((r) => r.id === openId) ?? null;
  const total = q.data?.total ?? rows.length;
  const filtered = trackerFiltered(f);
  const clear = () => setF(TRACKER_FILTERS);
  return (
    <Stack gap="md">
      <SegmentedControl
        value={state}
        onChange={(v) => setF({ state: v })}
        orientation={tabsOrientation}
        fullWidth={tabsOrientation === 'vertical'}
        style={{ alignSelf: tabsOrientation === 'vertical' ? 'stretch' : 'flex-start' }}
        aria-label="Which requests"
        data={TRACKER_STATES.map((s) => ({ value: s.value, label: stateTabLabel(s.value, q.data?.counts) }))}
      />
      {state === 'overdue' && q.data ? (
        <Text size="sm" c="dimmed">
          Waiting longer than {plural(q.data.slaHours, 'hour')}, the approval reminder time in Settings.
        </Text>
      ) : null}
      <Group gap="sm" wrap="wrap" align="flex-end">
        <DateField
          label="Requested from"
          value={f.from || null}
          onChange={(v) => setF({ from: v ?? '' })}
          w={{ base: 'calc(50% - 6px)', xs: 180 }}
        />
        <DateField label="To" value={f.to || null} onChange={(v) => setF({ to: v ?? '' })} w={{ base: 'calc(50% - 6px)', xs: 180 }} />
        <EmployeePicker label="Employee" value={f.employeeId || null} onChange={(v) => setF({ employeeId: v ?? '' })} />
        <Select
          label="Request type"
          placeholder="All types"
          clearable
          searchable
          value={f.objectType || null}
          onChange={(v) => setF({ objectType: v ?? '', ...(v && v !== 'leave_request' ? { leaveTypeId: '' } : {}) })}
          w={{ base: 'calc(50% - 6px)', xs: 200 }}
          data={q.data?.types ?? []}
        />
        {!f.objectType || f.objectType === 'leave_request' ? (
          <Select
            label="Leave type"
            placeholder="All leave types"
            clearable
            value={f.leaveTypeId || null}
            onChange={(v) => setF({ leaveTypeId: v ?? '' })}
            w={{ base: 'calc(50% - 6px)', xs: 180 }}
            data={(leaveTypes.data?.types ?? []).map((t) => ({ value: t.id, label: t.name_en }))}
          />
        ) : null}
        <Select
          label="Branch"
          placeholder="All branches"
          clearable
          searchable
          value={f.branchId || null}
          onChange={(v) => setF({ branchId: v ?? '' })}
          w={{ base: 'calc(50% - 6px)', xs: 180 }}
          data={(structure.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
        />
        <Select
          label="Department"
          placeholder="All departments"
          clearable
          searchable
          value={f.orgUnitId || null}
          onChange={(v) => setF({ orgUnitId: v ?? '' })}
          w={{ base: 'calc(50% - 6px)', xs: 200 }}
          data={(structure.data?.units ?? []).map((u) => ({ value: u.id, label: u.name_en }))}
        />
        {filtered ? (
          <Button variant="subtle" size="compact-sm" mb={6} leftSection={<IconFilterOff size={14} stroke={1.6} />} onClick={clear}>
            Clear filters
          </Button>
        ) : null}
        {q.data ? (
          <Text size="sm" c="dimmed" ml="auto" className="num" aria-live="polite">
            {plural(total, 'request')}
          </Text>
        ) : null}
      </Group>
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        caption="Approval tracker"
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        onRowClick={(r) => setOpenId(r.id)}
        rowLabel={(r) => `Open ${r.title} of ${r.employee?.name ?? 'the requester'}`}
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
        pageSizes={PAGE_SIZES}
        columnsId="approval-tracker"
        exportCsv={{
          filename: `approval-tracker-${state}`,
          onExport: () => wfApi.trackerCsv(params, `approval-tracker-${state}.csv`),
        }}
        emptyTitle={filtered ? 'No requests match these filters' : `No requests: ${trackerState(state).label.toLowerCase()}`}
        emptyHint={filtered ? 'Try other dates or clear the filters.' : 'Requests in this state appear here.'}
        {...(filtered ? { emptyAction: { label: 'Clear filters', onClick: clear } } : {})}
        columns={[
          {
            key: 'employee',
            header: 'Employee',
            render: (r) => (
              <div>
                <Text size="sm" fw={500}>
                  {r.employee?.name ?? '—'}
                </Text>
                <Text size="xs" c="dimmed">
                  {[r.employee?.code, r.employee?.designation].filter(Boolean).join(' · ')}
                </Text>
              </div>
            ),
          },
          {
            key: 'place',
            header: 'Place',
            render: (r) => (
              <div>
                <Text size="sm">{r.employee?.branch ?? '—'}</Text>
                <Text size="xs" c="dimmed">
                  {r.employee?.department ?? ''}
                </Text>
              </div>
            ),
          },
          { key: 'title', header: 'Request', render: (r) => r.title },
          { key: 'eventDate', header: 'Event date', render: (r) => <Bs date={r.eventDate} /> },
          { key: 'requestedAt', header: 'Requested on', render: (r) => <Bs date={nptDateOf(r.requestedAt)} /> },
          { key: 'levels', header: 'Levels', render: (r) => <Levels progress={r.progress} /> },
          { key: 'pendingOn', header: 'Pending on', render: (r) => pendingOnText(r) },
          { key: 'state', header: 'State', render: (r) => <State row={r} /> },
        ]}
      />
      <TrackerDrawer row={open} onClose={() => setOpenId(null)} onAction={setAction} />
      <OverrideModal
        action={action}
        row={open}
        onClose={() => setAction(null)}
        onDone={() => {
          setAction(null);
          setOpenId(null);
          void q.reload();
        }}
      />
    </Stack>
  );
}
