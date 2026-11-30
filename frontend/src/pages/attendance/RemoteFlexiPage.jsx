import {
  Anchor,
  Button,
  Checkbox,
  Chip,
  Drawer,
  Group,
  Modal,
  NumberInput,
  SegmentedControl,
  Select,
  Stack,
  Switch,
  Tabs,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { adToBs } from '@/lib/bs-calendar';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { flexi as flexiApi, leave as leaveApi, remote as remoteApi } from '../../api';
import { BsMonthPicker, DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { fmtDateShort, todayNpt } from '../../lib/format';
import { ARRANGEMENTS, CHANNELS, DAY_NAMES, arrangementText, hm, limitsText, planText, settlementPlan } from '../../lib/remoteFlexi';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const EMPTY = {
  name: '',
  arrangement: 'hybrid',
  defaultDays: [],
  weeklyLimit: null,
  monthlyLimit: null,
  attendanceRequired: true,
  channels: ['mobile', 'web'],
  recordLocation: true,
  active: true,
};
const REQ_STATUS = {
  pending: ['warning', 'Pending'],
  approved: ['success', 'Approved'],
  rejected: ['danger', 'Rejected'],
  cancelled: ['neutral', 'Cancelled'],
};

function CategoriesTab() {
  const q = useQuery(() => remoteApi.categories(), []);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const { id, people: _people, ...b } = form;
      const body = { ...b, name: b.name.trim(), defaultDays: b.arrangement === 'remote' ? [] : b.defaultDays.map(Number) };
      if (id) await remoteApi.updateCategory(id, body);
      else await remoteApi.createCategory(body);
      toast.ok(id ? 'Category saved.' : 'Category added.');
      setForm(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    setBusy(true);
    try {
      await remoteApi.deleteCategory(form.id);
      toast.ok('Category removed.');
      setForm(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const edit = (c) =>
    setForm({
      id: c.id,
      people: c.people,
      name: c.name,
      arrangement: c.arrangement,
      defaultDays: (c.default_days ?? []).map(String),
      weeklyLimit: c.weekly_limit,
      monthlyLimit: c.monthly_limit,
      attendanceRequired: c.attendance_required,
      channels: c.channels,
      recordLocation: c.record_location,
      active: c.active,
    });
  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Text size="sm" c="dimmed">
          Remote works from home every working day. Hybrid works from home on its default days without a request; other days need one.
        </Text>
        <Button onClick={() => setForm({ ...EMPTY, defaultDays: [] })}>Add category</Button>
      </Group>
      <DataTable
        rows={q.data?.categories ?? []}
        rowKey={(c) => c.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        onRowClick={edit}
        emptyTitle="No remote categories"
        emptyHint="Add one for the people who work from home all or part of the week."
        columns={[
          { key: 'name', header: 'Category', render: (c) => c.name },
          { key: 'arrangement', header: 'Arrangement', render: (c) => arrangementText(c) },
          { key: 'limits', header: 'Requests', render: (c) => limitsText(c) },
          {
            key: 'clock',
            header: 'Clock-in',
            render: (c) =>
              c.attendance_required
                ? `Needed, from ${c.channels.map((x) => (x === 'mobile' ? 'the app' : 'the web')).join(' or ')}`
                : 'Not needed',
          },
          { key: 'people', header: 'People', align: 'right', render: (c) => <span className="num">{c.people}</span> },
          {
            key: 'active',
            header: 'Status',
            render: (c) => <StatusPill tone={c.active ? 'success' : 'neutral'}>{c.active ? 'In use' : 'Off'}</StatusPill>,
          },
        ]}
      />
      <Drawer opened={!!form} onClose={() => setForm(null)} title={form?.id ? 'Edit category' : 'Add category'} position="right" size="md">
        {form ? (
          <Stack gap="md">
            <TextInput
              label="Name"
              required
              value={form.name}
              maxLength={80}
              onChange={(e) => setForm({ ...form, name: e.currentTarget.value })}
            />
            <SegmentedControl data={ARRANGEMENTS} value={form.arrangement} onChange={(v) => setForm({ ...form, arrangement: v })} />
            {form.arrangement === 'hybrid' ? (
              <Stack gap={6}>
                <Text size="sm" fw={500}>
                  Default days from home
                </Text>
                <Chip.Group multiple value={form.defaultDays} onChange={(v) => setForm({ ...form, defaultDays: v })}>
                  <Group gap={6}>
                    {DAY_NAMES.map((d, i) => (
                      <Chip key={d} value={String(i)} size="sm">
                        {d.slice(0, 3)}
                      </Chip>
                    ))}
                  </Group>
                </Chip.Group>
              </Stack>
            ) : null}
            <Group grow>
              <NumberInput
                label="Requests a week"
                description="Empty for no limit"
                min={0}
                max={7}
                value={form.weeklyLimit ?? ''}
                onChange={(v) => setForm({ ...form, weeklyLimit: v === '' ? null : Number(v) })}
              />
              <NumberInput
                label="Requests a month"
                description="Empty for no limit"
                min={0}
                max={32}
                value={form.monthlyLimit ?? ''}
                onChange={(v) => setForm({ ...form, monthlyLimit: v === '' ? null : Number(v) })}
              />
            </Group>
            <Switch
              label="Clock-in needed on remote days"
              description="Off: a remote day counts as worked without one."
              checked={form.attendanceRequired}
              onChange={(e) => setForm({ ...form, attendanceRequired: e.currentTarget.checked })}
            />
            <Checkbox.Group label="Clock in from" value={form.channels} onChange={(v) => v.length && setForm({ ...form, channels: v })}>
              <Group gap="md" mt={6}>
                {CHANNELS.map((c) => (
                  <Checkbox key={c.value} value={c.value} label={c.label} />
                ))}
              </Group>
            </Checkbox.Group>
            <Switch
              label="Record the location"
              checked={form.recordLocation}
              onChange={(e) => setForm({ ...form, recordLocation: e.currentTarget.checked })}
            />
            <Switch label="In use" checked={form.active} onChange={(e) => setForm({ ...form, active: e.currentTarget.checked })} />
            <Group justify="space-between">
              {form.id && !form.people ? (
                <Button variant="subtle" color="red" onClick={remove} disabled={busy}>
                  Remove
                </Button>
              ) : (
                <span />
              )}
              <Group gap="xs">
                <Button variant="default" onClick={() => setForm(null)}>
                  Cancel
                </Button>
                <Button onClick={save} loading={busy} disabled={!form.name.trim()}>
                  Save
                </Button>
              </Group>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
    </Stack>
  );
}

function PeopleTab() {
  const [history, setHistory] = useState(false);
  const q = useQuery(() => remoteApi.assignments({ history: history ? 'true' : 'false' }), [history]);
  const cats = useQuery(() => remoteApi.categories(), []);
  const [form, setForm] = useState(null);
  const [end, setEnd] = useState(null);
  const [busy, setBusy] = useState(false);
  const catOpts = (cats.data?.categories ?? []).filter((c) => c.active).map((c) => ({ value: c.id, label: c.name }));
  const save = async () => {
    setBusy(true);
    try {
      await remoteApi.assign({
        employeeIds: [form.employeeId],
        categoryId: form.categoryId,
        from: form.from,
        to: form.to || null,
        note: form.note,
      });
      toast.ok('Added to the category.');
      setForm(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Switch label="Show history" checked={history} onChange={(e) => setHistory(e.currentTarget.checked)} />
        <Button
          onClick={() => setForm({ employeeId: null, categoryId: null, from: todayNpt(), to: null, note: '' })}
          disabled={!catOpts.length}
        >
          Add people
        </Button>
      </Group>
      <DataTable
        rows={q.data?.assignments ?? []}
        rowKey={(a) => a.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle="Nobody is in a remote category"
        emptyHint="Add people to a category from a date."
        columns={[
          { key: 'emp', header: 'Employee', render: (a) => `${a.name_en} (${a.emp_code})` },
          { key: 'cat', header: 'Category', render: (a) => a.category_name },
          { key: 'from', header: 'From', render: (a) => fmtDateShort(a.from) },
          { key: 'to', header: 'To', render: (a) => (a.to ? fmtDateShort(a.to) : 'Open') },
          {
            key: 'status',
            header: 'Status',
            render: (a) => (
              <StatusPill tone={a.current ? 'success' : 'neutral'}>{a.current ? 'Current' : a.to ? 'Ended' : 'Starts later'}</StatusPill>
            ),
          },
          {
            key: 'act',
            header: '',
            align: 'right',
            render: (a) =>
              a.current || !a.to ? (
                <Button size="xs" variant="subtle" onClick={() => setEnd(a)}>
                  {a.current ? 'End' : 'Remove'}
                </Button>
              ) : null,
          },
        ]}
      />
      <Drawer opened={!!form} onClose={() => setForm(null)} title="Add people" position="right" size="md">
        {form ? (
          <Stack gap="md">
            <EmployeePicker required value={form.employeeId} onChange={(v) => setForm({ ...form, employeeId: v })} />
            <Select
              label="Category"
              required
              data={catOpts}
              value={form.categoryId}
              onChange={(v) => setForm({ ...form, categoryId: v })}
            />
            <DateField label="From" required value={form.from} onChange={(v) => setForm({ ...form, from: v })} />
            <DateField
              label="To"
              description="Leave empty to keep it open."
              value={form.to}
              onChange={(v) => setForm({ ...form, to: v })}
            />
            <TextInput label="Note" maxLength={300} value={form.note} onChange={(e) => setForm({ ...form, note: e.currentTarget.value })} />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setForm(null)}>
                Cancel
              </Button>
              <Button onClick={save} loading={busy} disabled={!form.employeeId || !form.categoryId || !form.from}>
                Add
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
      <ConfirmDialog
        opened={!!end}
        title={end?.current ? 'End this assignment?' : 'Remove this assignment?'}
        message={
          end?.current
            ? `${end?.name_en} leaves ${end?.category_name} from today. Days already worked keep it.`
            : `${end?.name_en} will not join ${end?.category_name}.`
        }
        confirmLabel={end?.current ? 'End' : 'Remove'}
        onClose={() => setEnd(null)}
        onConfirm={async () => {
          try {
            await remoteApi.unassign(end.id);
            setEnd(null);
            await q.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
    </Stack>
  );
}

function RequestsTab() {
  const [over, setOver] = useState('all');
  const q = useQuery(() => remoteApi.requests(over === 'over' ? { overLimit: 'true' } : {}), [over]);
  return (
    <Stack gap="md">
      <Group justify="space-between">
        <SegmentedControl
          data={[
            { value: 'all', label: 'All' },
            { value: 'over', label: 'Over the limit' },
          ]}
          value={over}
          onChange={setOver}
        />
        <Anchor component={Link} to="/approvals" size="sm">
          Open approvals
        </Anchor>
      </Group>
      <DataTable
        rows={q.data?.requests ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle="No work-from-home requests"
        columns={[
          { key: 'emp', header: 'Employee', render: (r) => `${r.name_en} (${r.emp_code})` },
          { key: 'date', header: 'Day', render: (r) => fmtDateShort(r.local_date) },
          { key: 'cat', header: 'Category', render: (r) => r.category_name ?? <Text c="dimmed">None</Text> },
          { key: 'reason', header: 'Reason', render: (r) => r.reason },
          {
            key: 'status',
            header: 'Status',
            render: (r) => {
              const [tone, label] = REQ_STATUS[r.status] ?? ['neutral', r.status];
              return <StatusPill tone={tone}>{label}</StatusPill>;
            },
          },
          { key: 'over', header: 'Limit', render: (r) => (r.over_limit ? <StatusPill tone="warning">Over the limit</StatusPill> : null) },
        ]}
      />
    </Stack>
  );
}

function FlexiTab() {
  const now = adToBs(todayNpt());
  const [month, setMonth] = useState({ year: now.year, month: now.month === 1 ? 12 : now.month - 1 });
  const q = useQuery(() => flexiApi.calculate(month.year, month.month), [month.year, month.month]);
  const hist = useQuery(() => flexiApi.history(month.year, month.month), [month.year, month.month]);
  const types = useQuery(() => leaveApi.types(), []);
  const [shortfall, setShortfall] = useState('carry');
  const [surplus, setSurplus] = useState('carry');
  const [leaveTypeId, setLeaveTypeId] = useState(null);
  const [confirm, setConfirm] = useState(false);
  const [reverse, setReverse] = useState(null);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const rows = q.data?.rows ?? [];
  const open = rows.filter((r) => !r.settlement);
  const reload = () => Promise.all([q.reload(), hist.reload()]);
  const doReverse = async () => {
    setBusy(true);
    try {
      await flexiApi.reverse(reverse.settlement.id, reason.trim());
      toast.ok('Settlement reversed.');
      setReverse(null);
      setReason('');
      await reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-end">
        <BsMonthPicker value={month} onChange={setMonth} label="Month" />
        <Group gap="md" align="flex-end">
          <Select
            label="Short of the target"
            data={[
              { value: 'carry', label: 'Carry to next month' },
              { value: 'leave', label: 'Deduct half days of leave' },
            ]}
            value={shortfall}
            onChange={(v) => v && setShortfall(v)}
            allowDeselect={false}
            w={220}
          />
          {shortfall === 'leave' ? (
            <Select
              label="Leave type"
              data={(types.data?.types ?? []).map((t) => ({ value: t.id, label: t.name_en ?? t.name ?? t.code }))}
              value={leaveTypeId}
              onChange={setLeaveTypeId}
              w={200}
            />
          ) : null}
          <Select
            label="Over the target"
            data={[
              { value: 'carry', label: 'Carry to next month' },
              { value: 'ot', label: 'Raise overtime' },
            ]}
            value={surplus}
            onChange={(v) => v && setSurplus(v)}
            allowDeselect={false}
            w={200}
          />
          <Button onClick={() => setConfirm(true)} disabled={!open.length || (shortfall === 'leave' && !leaveTypeId)}>
            Post settlement
          </Button>
        </Group>
      </Group>
      <DataTable
        rows={rows}
        rowKey={(r) => r.employee_id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle="Nobody worked a flexi shift this month"
        emptyHint="Give a shift the Flexi type and target hours in Shifts."
        columns={[
          { key: 'emp', header: 'Employee', render: (r) => `${r.name_en} (${r.emp_code})` },
          { key: 'days', header: 'Days', align: 'right', render: (r) => <span className="num">{r.days}</span> },
          { key: 'target', header: 'Target', align: 'right', render: (r) => <span className="num">{hm(r.target_min)}</span> },
          { key: 'worked', header: 'Worked', align: 'right', render: (r) => <span className="num">{hm(r.worked_min)}</span> },
          {
            key: 'carried',
            header: 'Carried in',
            align: 'right',
            render: (r) => <span className="num">{hm(r.carried_in_min, true)}</span>,
          },
          { key: 'balance', header: 'Balance', align: 'right', render: (r) => <span className="num">{hm(r.balance_min, true)}</span> },
          {
            key: 'plan',
            header: 'Settlement',
            render: (r) =>
              r.settlement ? (
                <StatusPill tone="success">
                  {`Posted: ${planText({ action: r.settlement.action, leaveDays: Number(r.settlement.leave_days), otMin: r.settlement.ot_min, carriedOut: r.settlement.carried_out_min })}`}
                </StatusPill>
              ) : (
                <Text size="sm">{planText(settlementPlan(r, shortfall, surplus))}</Text>
              ),
          },
          {
            key: 'act',
            header: '',
            align: 'right',
            render: (r) =>
              r.settlement ? (
                <Button size="xs" variant="subtle" onClick={() => setReverse(r)}>
                  Reverse
                </Button>
              ) : null,
          },
        ]}
      />
      {(hist.data?.settlements ?? []).some((s) => s.status === 'reversed') ? (
        <Stack gap="xs">
          <SectionTitle>Reversed</SectionTitle>
          {hist.data.settlements
            .filter((s) => s.status === 'reversed')
            .map((s) => (
              <Text key={s.id} size="sm">
                {s.name_en}:{' '}
                {planText({ action: s.action, leaveDays: Number(s.leave_days), otMin: s.ot_min, carriedOut: s.carried_out_min })}.{' '}
                <Text span c="dimmed">
                  {s.reverse_reason}
                </Text>
              </Text>
            ))}
        </Stack>
      ) : null}
      <ConfirmDialog
        opened={confirm}
        title="Post the settlement?"
        message={`${open.length} ${open.length === 1 ? 'person' : 'people'} are settled for this month. Leave and overtime are posted once; a settlement can be reversed with a reason.`}
        confirmLabel="Post"
        color="blue"
        onClose={() => setConfirm(false)}
        onConfirm={async () => {
          try {
            const r = await flexiApi.post({ bsYear: month.year, bsMonth: month.month, shortfall, surplus, leaveTypeId });
            toast.ok(`${r.posted} settled.`);
            setConfirm(false);
            await reload();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
      <Modal opened={!!reverse} onClose={() => setReverse(null)} title="Reverse the settlement" centered>
        <Stack gap="md">
          <Text size="sm">The leave is given back and the overtime withdrawn. Payroll must not have paid it yet.</Text>
          <Textarea label="Reason" required minRows={2} maxLength={500} value={reason} onChange={(e) => setReason(e.currentTarget.value)} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setReverse(null)}>
              Cancel
            </Button>
            <Button color="red" onClick={doReverse} loading={busy} disabled={reason.trim().length < 3}>
              Reverse
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}

/**
 * RigoHR's Remote work settings, Remote employees, Remote requests and Flexi settlement (AT-22), under Attendance
 * setup. URL: `tab` = categories | people | requests | flexi.
 */
export default function RemoteFlexiPage() {
  const [f, setF] = useUrlFilters({ tab: 'categories' });
  return (
    <Stack gap="lg">
      <PageHeader title="Remote and flexi" subtitle="Who works from home and when, the request limits, and settling flexi hours." />
      <Tabs value={f.tab} onChange={(v) => setF({ tab: v })} keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="categories">Categories</Tabs.Tab>
          <Tabs.Tab value="people">People</Tabs.Tab>
          <Tabs.Tab value="requests">Requests</Tabs.Tab>
          <Tabs.Tab value="flexi">Flexi settlement</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="categories" pt="md">
          <CategoriesTab />
        </Tabs.Panel>
        <Tabs.Panel value="people" pt="md">
          <PeopleTab />
        </Tabs.Panel>
        <Tabs.Panel value="requests" pt="md">
          <RequestsTab />
        </Tabs.Panel>
        <Tabs.Panel value="flexi" pt="md">
          <FlexiTab />
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}
