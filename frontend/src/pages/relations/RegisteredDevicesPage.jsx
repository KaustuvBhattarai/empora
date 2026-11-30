import { Alert, Button, Group, Paper, SegmentedControl, Stack, Switch, Text } from '@mantine/core';
import { useState } from 'react';
import { Drawer } from '@/components/Panel';
import { relations } from '../../api/relations';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { ExpandableText } from '../../components/ExpandableText';
import { PageHeader } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { relativeTime } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const STATUS = {
  pending: { label: 'Waiting', tone: 'warning' },
  approved: { label: 'Approved', tone: 'success' },
  rejected: { label: 'Not approved', tone: 'danger' },
  revoked: { label: 'Deleted', tone: 'neutral' },
};
// Rigo's Mobile Devices tabs.
const VIEWS = [
  { value: 'all', label: 'All' },
  { value: 'changes', label: 'Change requests' },
  { value: 'registered', label: 'Registered' },
  { value: 'unregistered', label: 'Not registered' },
  { value: 'terminated', label: 'Terminated' },
];
const EMPTY = {
  all: 'No devices registered',
  changes: 'No change requests',
  registered: 'No approved devices',
  unregistered: 'Everyone covered has an approved device',
  terminated: 'No devices of people who left',
};
const DONE = { approve: 'Approved.', reject: 'Not approved.', revoke: 'Deleted.', reset: 'Reset. They can register the phone again.' };

const who = (name, code) => (
  <>
    <Text size="sm">{name}</Text>
    <Text size="xs" c="dimmed">
      {code}
    </Text>
  </>
);

const deviceCell = (r) => (
  <>
    <Text size="sm">{r.label}</Text>
    {r.user_agent ? (
      <ExpandableText size="xs" c="dimmed" lines={1} maw={320} more="Show details" less="Hide details">
        {r.user_agent}
      </ExpandableText>
    ) : null}
  </>
);

const statusCell = (r) => (
  <StatusPill tone={STATUS[r.status]?.tone}>{r.reset ? 'Reset' : (STATUS[r.status]?.label ?? r.status)}</StatusPill>
);

/** Every device one person has had, newest first, with who decided it. */
function HistoryDrawer({ person, onClose }) {
  const q = useQuery(() => (person ? relations.deviceHistory(person.id) : Promise.resolve(null)), [person?.id]);
  return (
    <Drawer opened={!!person} onClose={onClose} size="lg" title={person ? `Devices of ${person.name}` : 'Devices'}>
      <DataTable
        rows={q.data?.devices ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        emptyTitle="No devices registered"
        columns={[
          { key: 'd', header: 'Device', render: deviceCell },
          { key: 'w', header: 'Registered', render: (r) => relativeTime(r.requested_at) },
          {
            key: 'by',
            header: 'Decided',
            render: (r) =>
              r.decided_at ? (
                <Text size="sm">
                  {relativeTime(r.decided_at)}
                  {r.decided_by_name ? ` by ${r.decided_by_name}` : ''}
                </Text>
              ) : (
                ''
              ),
          },
          { key: 'u', header: 'Last clock-in', render: (r) => (r.last_used_at ? relativeTime(r.last_used_at) : '') },
          { key: 's', header: 'Status', render: statusCell },
        ]}
      />
    </Drawer>
  );
}

/** HR: the phones and computers employees may clock in from (Rigo's Mobile Devices), and the rule on or off. */
export default function RegisteredDevicesPage() {
  const policy = useQuery(() => relations.policy(), []);
  const [f, setFilters] = useUrlFilters({ view: 'all' });
  const view = VIEWS.some((v) => v.value === f.view) ? f.view : 'all';
  const q = useQuery(() => relations.deviceRegister(view), [view]);
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const on = !!policy.data?.policy.registeredDevicesOnly;
  const counts = q.data?.counts ?? {};
  const act = async (d, action) => {
    try {
      await relations.decideDevice(d.id, action);
      toast.ok(DONE[action]);
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const peopleView = view === 'unregistered';
  return (
    <Stack gap="lg">
      <PageHeader
        title="Clock-in devices"
        subtitle="Stop clock-ins from someone else's phone: when this is on, the website and app accept clock-ins only from devices you approved for that person. Device terminals and kiosks are not affected."
      />
      <Paper withBorder p="md">
        <Group justify="space-between" wrap="nowrap">
          <div>
            <Text fw={600}>Clock in only from registered devices</Text>
            <Text size="sm" c="dimmed">
              Employees register their phone under My attendance, Clock-in devices. Up to three each.
            </Text>
          </div>
          <Switch
            aria-label="Clock in only from registered devices"
            checked={on}
            disabled={!policy.data || busy}
            onChange={async (e) => {
              const next = e.currentTarget.checked;
              setBusy(true);
              try {
                await relations.savePolicy({ ...policy.data.policy, registeredDevicesOnly: next });
                toast.ok(next ? 'Clock-in now needs a registered device.' : 'Any device can clock in again.');
                await policy.reload();
                await q.reload();
              } catch (err) {
                toast.err(err);
              } finally {
                setBusy(false);
              }
            }}
          />
        </Group>
        {on ? (
          <Alert mt="sm" variant="light" color="orange">
            People without an approved device cannot clock in from the website until you approve one.
          </Alert>
        ) : null}
      </Paper>
      <SegmentedControl
        size="xs"
        value={view}
        onChange={(v) => setFilters({ view: v })}
        aria-label="Which devices"
        style={{ alignSelf: 'flex-start', maxWidth: '100%', overflowX: 'auto' }}
        data={VIEWS.map((v) => ({ value: v.value, label: counts[v.value] ? `${v.label} (${counts[v.value]})` : v.label }))}
      />
      {peopleView ? (
        <DataTable
          rows={q.data?.people ?? []}
          rowKey={(r) => r.id}
          loading={q.loading}
          error={q.error}
          onRetry={() => void q.reload()}
          emptyTitle={q.data && !q.data.required ? 'Registered devices are not required' : EMPTY.unregistered}
          emptyHint={q.data && !q.data.required ? 'Turn on the rule above to see who still needs to register a phone.' : undefined}
          columns={[
            { key: 'e', header: 'Employee', render: (r) => who(r.name_en, r.emp_code) },
            { key: 'p', header: 'Placed in', render: (r) => [r.department_name, r.branch_name].filter(Boolean).join(', ') },
            {
              key: 's',
              header: 'Status',
              render: (r) => (
                <StatusPill tone={r.waiting ? 'warning' : 'neutral'}>{r.waiting ? 'Waiting for approval' : 'No device'}</StatusPill>
              ),
            },
            {
              key: 'h',
              header: '',
              align: 'right',
              render: (r) => (
                <Button size="compact-xs" variant="subtle" onClick={() => setHistory({ id: r.id, name: r.name_en })}>
                  History
                </Button>
              ),
            },
          ]}
        />
      ) : (
        <DataTable
          rows={q.data?.devices ?? []}
          rowKey={(r) => r.id}
          loading={q.loading}
          error={q.error}
          onRetry={() => void q.reload()}
          emptyTitle={EMPTY[view]}
          columns={[
            { key: 'e', header: 'Employee', render: (r) => who(r.employee_name, r.emp_code) },
            { key: 'd', header: 'Device', render: deviceCell },
            { key: 'w', header: 'Registered', render: (r) => relativeTime(r.requested_at) },
            { key: 'u', header: 'Last clock-in', render: (r) => (r.last_used_at ? relativeTime(r.last_used_at) : '') },
            { key: 's', header: 'Status', render: statusCell },
            {
              key: 'a',
              header: '',
              align: 'right',
              render: (r) => (
                <Group gap={4} justify="flex-end" wrap="nowrap">
                  {r.status === 'pending' ? (
                    <>
                      <Button size="compact-xs" onClick={() => act(r, 'approve')}>
                        Approve
                      </Button>
                      <Button size="compact-xs" variant="default" onClick={() => act(r, 'reject')}>
                        Reject
                      </Button>
                    </>
                  ) : null}
                  {r.status === 'approved' ? (
                    <Button size="compact-xs" variant="default" onClick={() => setConfirm({ device: r, action: 'reset' })}>
                      Reset
                    </Button>
                  ) : null}
                  {r.status === 'approved' || r.status === 'pending' ? (
                    <Button size="compact-xs" variant="subtle" color="red" onClick={() => setConfirm({ device: r, action: 'revoke' })}>
                      Delete
                    </Button>
                  ) : null}
                  <Button size="compact-xs" variant="subtle" onClick={() => setHistory({ id: r.employee_id, name: r.employee_name })}>
                    History
                  </Button>
                </Group>
              ),
            },
          ]}
        />
      )}
      <HistoryDrawer person={history} onClose={() => setHistory(null)} />
      <ConfirmDialog
        opened={!!confirm}
        title={confirm?.action === 'reset' ? 'Reset device' : 'Delete device'}
        message={
          confirm?.action === 'reset'
            ? `${confirm.device.employee_name} can no longer clock in from "${confirm.device.label}" until they register it again and you approve it.`
            : `${confirm?.device.employee_name ?? ''} can no longer clock in from "${confirm?.device.label ?? ''}". It stays in their device history.`
        }
        confirmLabel={confirm?.action === 'reset' ? 'Reset' : 'Delete'}
        onClose={() => setConfirm(null)}
        onConfirm={() => act(confirm.device, confirm.action)}
      />
    </Stack>
  );
}
