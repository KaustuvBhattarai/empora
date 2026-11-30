import {
  ActionIcon,
  Button,
  Group,
  MultiSelect,
  Paper,
  SegmentedControl,
  Select,
  Stack,
  Switch,
  Text,
  TextInput,
  Textarea,
} from '@mantine/core';
import { IconPlus, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { Drawer } from '@/components/Panel';
import { auth as authApi } from '../../api';
import { ACCESS_ACTION, ACCESS_STATUS, access as accessApi } from '../../api/access';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { fmtDateShort, nptDateOf } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { AccessRequestDrawer } from './AccessRequestDrawer';

const ICON = { size: 16, stroke: 1.6 };
const TABS = [
  { value: 'systems', label: 'Systems' },
  { value: 'groups', label: 'Access groups' },
  { value: 'tracker', label: 'Approvals tracker' },
  { value: 'log', label: 'Change log' },
];

export const accessWhat = (r) => (r.role_name ? `${r.system_name} as ${r.role_name}` : r.system_name);
const when = (ts) => (ts ? fmtDateShort(nptDateOf(ts)) : '');

/** A system: its name, owner and status, its roles, and who holds it now. */
function SystemDrawer({ system, onClose, users, onSaved }) {
  const [form, setForm] = useState(null);
  const [role, setRole] = useState('');
  const [busy, setBusy] = useState(false);
  const holders = useQuery(() => (system?.id ? accessApi.holders(system.id) : Promise.resolve({ holders: [] })), [system?.id]);
  const f =
    form ??
    (system
      ? {
          name: system.name ?? '',
          description: system.description ?? '',
          ownerUserId: system.owner_user_id ?? null,
          active: system.active ?? true,
        }
      : null);
  const close = () => {
    setForm(null);
    setRole('');
    onClose();
  };
  const save = async () => {
    setBusy(true);
    try {
      const body = { name: f.name.trim(), description: f.description.trim() || null, ownerUserId: f.ownerUserId || null, active: f.active };
      if (system.id) await accessApi.updateSystem(system.id, body);
      else await accessApi.addSystem(body);
      toast.ok('Saved.');
      close();
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const run = async (fn, done) => {
    try {
      await fn();
      if (done) toast.ok(done);
      onSaved();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Drawer
      opened={!!system}
      onClose={close}
      position="right"
      size="lg"
      title={<Text fw={600}>{system?.id ? system.name : 'Add a system'}</Text>}
    >
      {f ? (
        <Stack gap="md">
          <TextInput
            label="Name"
            required
            maxLength={120}
            value={f.name}
            onChange={(e) => setForm({ ...f, name: e.currentTarget.value })}
          />
          <Textarea
            label="Description (optional)"
            autosize
            minRows={2}
            maxLength={2000}
            value={f.description}
            onChange={(e) => setForm({ ...f, description: e.currentTarget.value })}
          />
          <Select
            label="Owner"
            description="Approves who gets access and confirms removals. Without one, HR decides."
            placeholder="No owner"
            clearable
            searchable
            value={f.ownerUserId}
            onChange={(v) => setForm({ ...f, ownerUserId: v })}
            data={(users ?? []).map((u) => ({ value: u.id, label: u.name }))}
          />
          {system?.id ? (
            <Switch
              label="In use"
              description="A system switched off is given to nobody new; what people hold stays listed."
              checked={f.active}
              onChange={(e) => setForm({ ...f, active: e.currentTarget.checked })}
            />
          ) : null}
          <Group justify="flex-end">
            <Button variant="default" onClick={close}>
              Cancel
            </Button>
            <Button loading={busy} disabled={!f.name.trim()} onClick={save}>
              Save
            </Button>
          </Group>
          {system?.id ? (
            <>
              <Text fw={600} size="sm">
                Roles
              </Text>
              {(system.roles ?? []).map((r) => (
                <Group key={r.id} justify="space-between" wrap="nowrap">
                  <Text size="sm">
                    {r.name}{' '}
                    <Text span size="xs" c="dimmed">
                      · {r.holders} {r.holders === 1 ? 'person' : 'people'}
                    </Text>
                  </Text>
                  <ActionIcon
                    variant="subtle"
                    color="gray"
                    aria-label={`Remove ${r.name}`}
                    onClick={() => run(() => accessApi.deleteRole(r.id), 'Role removed.')}
                  >
                    <IconTrash size={14} />
                  </ActionIcon>
                </Group>
              ))}
              <Group gap="xs" wrap="nowrap">
                <TextInput
                  aria-label="New role"
                  placeholder="User, approver, administrator"
                  maxLength={80}
                  value={role}
                  onChange={(e) => setRole(e.currentTarget.value)}
                  style={{ flex: 1 }}
                />
                <Button
                  variant="default"
                  disabled={!role.trim()}
                  onClick={() =>
                    run(async () => {
                      await accessApi.addRole(system.id, { name: role.trim() });
                      setRole('');
                    }, 'Role added.')
                  }
                >
                  Add role
                </Button>
              </Group>
              <Text fw={600} size="sm">
                Who has it
              </Text>
              <DataTable
                rows={holders.data?.holders ?? []}
                rowKey={(h) => `${h.employee_id}-${h.role_id}`}
                loading={holders.loading}
                emptyTitle="Nobody has it yet"
                columns={[
                  { key: 'e', header: 'Employee', render: (h) => `${h.employee_name} (${h.emp_code})` },
                  { key: 'r', header: 'Role', render: (h) => h.role_name ?? '' },
                  { key: 'd', header: 'Since', render: (h) => when(h.decided_at) },
                ]}
              />
            </>
          ) : null}
        </Stack>
      ) : null}
    </Drawer>
  );
}

/** An access group: roles of one or more systems given together. */
function GroupDrawer({ group, systems, onClose, onSaved }) {
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const f =
    form ??
    (group ? { name: group.name ?? '', description: group.description ?? '', roleIds: (group.roles ?? []).map((r) => r.id) } : null);
  const options = systems
    .map((s) => ({ group: s.name, items: s.roles.map((r) => ({ value: r.id, label: `${s.name} as ${r.name}` })) }))
    .filter((g) => g.items.length);
  const close = () => {
    setForm(null);
    onClose();
  };
  const save = async () => {
    setBusy(true);
    try {
      const body = { name: f.name.trim(), description: f.description.trim() || null, roleIds: f.roleIds };
      if (group.id) await accessApi.updateGroup(group.id, body);
      else await accessApi.addGroup(body);
      toast.ok('Saved.');
      close();
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer
      opened={!!group}
      onClose={close}
      position="right"
      size="md"
      title={<Text fw={600}>{group?.id ? group.name : 'Add an access group'}</Text>}
    >
      {f ? (
        <Stack gap="md">
          <TextInput label="Name" required maxLength={80} value={f.name} onChange={(e) => setForm({ ...f, name: e.currentTarget.value })} />
          <Textarea
            label="Description (optional)"
            autosize
            minRows={2}
            maxLength={2000}
            value={f.description}
            onChange={(e) => setForm({ ...f, description: e.currentTarget.value })}
          />
          <MultiSelect
            label="Roles given together"
            description="Add roles to systems first, under Systems."
            searchable
            value={f.roleIds}
            onChange={(v) => setForm({ ...f, roleIds: v })}
            data={options}
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={close}>
              Cancel
            </Button>
            <Button loading={busy} disabled={!f.name.trim() || !f.roleIds.length} onClick={save}>
              Save
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Drawer>
  );
}

function ChangesTable({ rows, loading, error, onRetry, onWithdraw, emptyTitle }) {
  return (
    <DataTable
      rows={rows}
      rowKey={(r) => r.id}
      loading={loading}
      error={error}
      onRetry={onRetry}
      emptyTitle={emptyTitle}
      columns={[
        { key: 'w', header: 'Asked', render: (r) => when(r.created_at) },
        {
          key: 'e',
          header: 'Employee',
          render: (r) => (
            <div>
              <Text size="sm">{r.employee_name}</Text>
              <Text size="xs" c="dimmed">
                {r.emp_code}
              </Text>
            </div>
          ),
        },
        {
          key: 'c',
          header: 'Change',
          render: (r) => (
            <div>
              <Text size="sm">
                {ACCESS_ACTION[r.action]}: {accessWhat(r)}
              </Text>
              {r.reason || r.group_name ? (
                <Text size="xs" c="dimmed" lineClamp={2}>
                  {[r.group_name ? `Access group ${r.group_name}` : null, r.reason].filter(Boolean).join(' · ')}
                </Text>
              ) : null}
            </div>
          ),
        },
        { key: 'b', header: 'Asked by', render: (r) => r.requested_by_name ?? '' },
        {
          key: 'd',
          header: 'Decided by',
          render: (r) =>
            r.decided_by_name ? (
              <div>
                <Text size="sm">{r.decided_by_name}</Text>
                <Text size="xs" c="dimmed" lineClamp={2}>
                  {[when(r.decided_at), r.decision_note].filter(Boolean).join(' · ')}
                </Text>
              </div>
            ) : (
              <Text size="xs" c="dimmed">
                {r.owner_name ? `Waiting for ${r.owner_name}` : 'Waiting for HR'}
              </Text>
            ),
        },
        {
          key: 's',
          header: 'Status',
          render: (r) => (
            <StatusPill tone={ACCESS_STATUS[r.status]?.tone} size="sm">
              {ACCESS_STATUS[r.status]?.label ?? r.status}
            </StatusPill>
          ),
        },
        ...(onWithdraw
          ? [
              {
                key: 'a',
                header: '',
                align: 'right',
                render: (r) =>
                  r.status === 'pending' ? (
                    <Button size="compact-xs" variant="subtle" color="gray" onClick={() => onWithdraw(r)}>
                      Withdraw
                    </Button>
                  ) : null,
              },
            ]
          : []),
      ]}
    />
  );
}

/** Settings › System access, as Rigo's Systems and Access: systems, roles and access groups; the approvals tracker; the change log. */
export default function SystemAccessPage() {
  const [tab, setTab] = useState('systems');
  const [filters, setFilters] = useState({ status: 'pending', systemId: null });
  const q = useQuery(() => accessApi.systems(), []);
  const users = useQuery(() => authApi.users(), []);
  const shown = Object.fromEntries(Object.entries(filters).filter(([, v]) => v));
  const tracker = useQuery(
    () => (tab === 'tracker' ? accessApi.requests(shown) : Promise.resolve(null)),
    [tab, filters.status, filters.systemId],
  );
  const log = useQuery(
    () => (tab === 'log' ? accessApi.log(filters.systemId ? { systemId: filters.systemId } : {}) : Promise.resolve(null)),
    [tab, filters.systemId],
  );
  const [system, setSystem] = useState(null);
  const [group, setGroup] = useState(null);
  const [asking, setAsking] = useState(false);
  const [removing, setRemoving] = useState(null);
  const systems = q.data?.systems ?? [];
  const reload = async () => {
    await q.reload();
    if (system?.id) {
      const fresh = (await accessApi.systems()).systems.find((s) => s.id === system.id);
      if (fresh) setSystem(fresh);
    }
  };
  const withdraw = async (r) => {
    try {
      await accessApi.cancel(r.id);
      toast.ok('Withdrawn.');
      await tracker.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const systemFilter = (
    <Select
      aria-label="System"
      placeholder="All systems"
      clearable
      value={filters.systemId}
      onChange={(v) => setFilters({ ...filters, systemId: v })}
      data={systems.map((s) => ({ value: s.id, label: s.name }))}
      w={200}
    />
  );
  return (
    <Stack gap="md">
      <PageHeader
        title="System access"
        subtitle="The company's systems, who holds which role, and every change asked for. Each change waits for the system's owner."
        actions={
          <Button leftSection={<IconPlus {...ICON} />} onClick={() => setAsking(true)}>
            Ask for a change
          </Button>
        }
      />
      <SegmentedControl value={tab} onChange={setTab} data={TABS} style={{ alignSelf: 'flex-start' }} />
      {tab === 'systems' ? (
        <>
          <Button variant="default" style={{ alignSelf: 'flex-start' }} leftSection={<IconPlus {...ICON} />} onClick={() => setSystem({})}>
            Add a system
          </Button>
          <DataTable
            rows={systems}
            rowKey={(s) => s.id}
            loading={q.loading}
            error={q.error}
            onRetry={() => void q.reload()}
            onRowClick={setSystem}
            emptyTitle="No systems yet"
            emptyHint="Add email, the accounting package or the ERP, with the person who approves access to it."
            columns={[
              {
                key: 'n',
                header: 'System',
                render: (s) => (
                  <div>
                    <Group gap={6}>
                      <Text size="sm" fw={500}>
                        {s.name}
                      </Text>
                      {!s.active ? (
                        <StatusPill tone="neutral" size="xs">
                          Off
                        </StatusPill>
                      ) : null}
                    </Group>
                    <Text size="xs" c="dimmed" lineClamp={1}>
                      {s.roles.map((r) => r.name).join(', ') || 'No roles'}
                    </Text>
                  </div>
                ),
              },
              {
                key: 'o',
                header: 'Owner',
                render: (s) =>
                  s.owner_name ?? (
                    <Text size="xs" c="dimmed">
                      HR decides
                    </Text>
                  ),
              },
              { key: 'h', header: 'People', align: 'right', render: (s) => <span className="num">{s.holders}</span> },
              {
                key: 'w',
                header: 'Waiting',
                align: 'right',
                render: (s) =>
                  s.waiting ? (
                    <StatusPill tone="warning" size="sm">
                      {s.waiting}
                    </StatusPill>
                  ) : (
                    <span className="num">0</span>
                  ),
              },
              {
                key: 'x',
                header: '',
                align: 'right',
                render: (s) =>
                  s.holders || s.waiting ? null : (
                    <Button
                      size="compact-xs"
                      variant="subtle"
                      color="red"
                      onClick={(e) => {
                        e.stopPropagation();
                        setRemoving(s);
                      }}
                    >
                      Remove
                    </Button>
                  ),
              },
            ]}
          />
        </>
      ) : null}
      {tab === 'groups' ? (
        <>
          <Button variant="default" style={{ alignSelf: 'flex-start' }} leftSection={<IconPlus {...ICON} />} onClick={() => setGroup({})}>
            Add an access group
          </Button>
          <DataTable
            rows={q.data?.groups ?? []}
            rowKey={(g) => g.id}
            loading={q.loading}
            onRowClick={setGroup}
            emptyTitle="No access groups yet"
            emptyHint="Group the roles a new joiner in a role needs, and ask for them in one go."
            columns={[
              {
                key: 'n',
                header: 'Access group',
                render: (g) => (
                  <div>
                    <Text size="sm" fw={500}>
                      {g.name}
                    </Text>
                    <Text size="xs" c="dimmed" lineClamp={2}>
                      {g.roles.map((r) => `${r.system_name} as ${r.name}`).join(', ')}
                    </Text>
                  </div>
                ),
              },
              {
                key: 'x',
                header: '',
                align: 'right',
                render: (g) => (
                  <Button
                    size="compact-xs"
                    variant="subtle"
                    color="red"
                    onClick={async (e) => {
                      e.stopPropagation();
                      try {
                        await accessApi.deleteGroup(g.id);
                        toast.ok('Removed.');
                        await q.reload();
                      } catch (err) {
                        toast.err(err);
                      }
                    }}
                  >
                    Remove
                  </Button>
                ),
              },
            ]}
          />
        </>
      ) : null}
      {tab === 'tracker' ? (
        <>
          <Group gap="sm">
            <Select
              aria-label="Status"
              placeholder="Any status"
              clearable
              value={filters.status}
              onChange={(v) => setFilters({ ...filters, status: v })}
              data={Object.entries(ACCESS_STATUS).map(([value, s]) => ({ value, label: s.label }))}
              w={160}
            />
            {systemFilter}
          </Group>
          <ChangesTable
            rows={tracker.data?.requests ?? []}
            loading={tracker.loading}
            error={tracker.error}
            onRetry={() => void tracker.reload()}
            onWithdraw={withdraw}
            emptyTitle="Nothing waiting"
          />
        </>
      ) : null}
      {tab === 'log' ? (
        <>
          <Group gap="sm">{systemFilter}</Group>
          <ChangesTable
            rows={log.data?.log ?? []}
            loading={log.loading}
            error={log.error}
            onRetry={() => void log.reload()}
            emptyTitle="No access changes yet"
          />
        </>
      ) : null}
      <Paper withBorder p="sm" radius="md">
        <Text size="xs" c="dimmed">
          Owners decide in Approvals. An employee&apos;s access is also on their record, under Lifecycle, and an exit&apos;s system access
          task lists what they hold.
        </Text>
      </Paper>

      <SystemDrawer system={system} users={users.data?.users} onClose={() => setSystem(null)} onSaved={reload} />
      <GroupDrawer group={group} systems={systems} onClose={() => setGroup(null)} onSaved={() => void q.reload()} />
      <AccessRequestDrawer
        opened={asking}
        onClose={() => setAsking(false)}
        systems={q.data}
        onDone={() => {
          void q.reload();
          if (tab === 'tracker') void tracker.reload();
        }}
      />
      <ConfirmDialog
        opened={!!removing}
        title="Remove system?"
        confirmLabel="Remove"
        message={removing ? `${removing.name} and its roles will be removed. Nobody has had access to it.` : ''}
        onConfirm={async () => {
          try {
            await accessApi.deleteSystem(removing.id);
            toast.ok('Removed.');
            await q.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
        onClose={() => setRemoving(null)}
      />
    </Stack>
  );
}
