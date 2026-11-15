import { Alert, Button, Group, Paper, SegmentedControl, Stack, Switch, Text } from '@mantine/core';
import { useState } from 'react';
import { relations } from '../../api/relations';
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
  revoked: { label: 'Removed', tone: 'neutral' },
};

/** HR: approve the phones and computers employees may clock in from, and switch the rule on or off. */
export default function RegisteredDevicesPage() {
  const policy = useQuery(() => relations.policy(), []);
  const [f, setFilters] = useUrlFilters({ status: 'pending' });
  const status = f.status === 'all' ? 'all' : 'pending';
  const q = useQuery(() => relations.devices(status), [status]);
  const [busy, setBusy] = useState(false);
  const on = !!policy.data?.policy.registeredDevicesOnly;
  const act = async (d, action) => {
    try {
      await relations.decideDevice(d.id, action);
      toast.ok(action === 'approve' ? 'Approved.' : action === 'reject' ? 'Not approved.' : 'Removed.');
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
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
      <Group justify="flex-end">
        <SegmentedControl
          size="xs"
          value={status}
          onChange={(v) => setFilters({ status: v })}
          aria-label="Which devices"
          data={[
            { value: 'pending', label: 'Waiting' },
            { value: 'all', label: 'All' },
          ]}
        />
      </Group>
      <DataTable
        rows={q.data?.devices ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        emptyTitle={status === 'pending' ? 'Nothing to approve' : 'No devices registered'}
        columns={[
          {
            key: 'e',
            header: 'Employee',
            render: (r) => (
              <>
                <Text size="sm">{r.employee_name}</Text>
                <Text size="xs" c="dimmed">
                  {r.emp_code}
                </Text>
              </>
            ),
          },
          {
            key: 'd',
            header: 'Device',
            render: (r) => (
              <>
                <Text size="sm">{r.label}</Text>
                {r.user_agent ? (
                  <ExpandableText size="xs" c="dimmed" lines={1} maw={320} more="Show details" less="Hide details">
                    {r.user_agent}
                  </ExpandableText>
                ) : null}
              </>
            ),
          },
          { key: 'w', header: 'Registered', render: (r) => relativeTime(r.requested_at) },
          { key: 'u', header: 'Last clock-in', render: (r) => (r.last_used_at ? relativeTime(r.last_used_at) : '') },
          {
            key: 's',
            header: 'Status',
            render: (r) => <StatusPill tone={STATUS[r.status]?.tone}>{STATUS[r.status]?.label ?? r.status}</StatusPill>,
          },
          {
            key: 'a',
            header: '',
            align: 'right',
            render: (r) =>
              r.status === 'pending' ? (
                <Group gap={4} justify="flex-end" wrap="nowrap">
                  <Button size="compact-xs" onClick={() => act(r, 'approve')}>
                    Approve
                  </Button>
                  <Button size="compact-xs" variant="default" onClick={() => act(r, 'reject')}>
                    Reject
                  </Button>
                </Group>
              ) : r.status === 'approved' ? (
                <Button size="compact-xs" variant="subtle" color="red" onClick={() => act(r, 'revoke')}>
                  Remove
                </Button>
              ) : null,
          },
        ]}
      />
    </Stack>
  );
}
