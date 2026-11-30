import { Button, Group, Stack, Text } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { ACCESS_ACTION, access as accessApi } from '../../api/access';
import { DataTable } from '../../components/DataTable';
import { SectionTitle } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { fmtDateShort, nptDateOf } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { AccessRequestDrawer } from '../hr/AccessRequestDrawer';

const ICON = { size: 16, stroke: 1.6 };
const what = (r) => (r.role_name ? `${r.system_name} as ${r.role_name}` : r.system_name);

/** The access check on the employee record (EV-28): the systems the person holds, changes waiting for an owner, and
 *  asking for a new one. HR. */
export function EmployeeSystemAccess({ employeeId }) {
  const q = useQuery(() => accessApi.employee(employeeId), [employeeId]);
  const systems = useQuery(() => accessApi.systems(), []);
  const [asking, setAsking] = useState(null);
  const holds = q.data?.holds ?? [];
  const waiting = q.data?.waiting ?? [];
  const withdraw = async (r) => {
    try {
      await accessApi.cancel(r.id);
      toast.ok('Withdrawn.');
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <div>
      <SectionTitle
        hint="Systems this person holds, from the system access register. Each change waits for the system's owner."
        actions={
          <Group gap="xs">
            {holds.length ? (
              <Button size="xs" variant="subtle" color="gray" onClick={() => setAsking({ action: 'revoke' })}>
                Remove access
              </Button>
            ) : null}
            <Button size="xs" variant="subtle" leftSection={<IconPlus {...ICON} />} onClick={() => setAsking({ action: 'grant' })}>
              Give access
            </Button>
          </Group>
        }
      >
        System access
      </SectionTitle>
      <Stack gap="sm">
        <DataTable
          rows={holds}
          rowKey={(h) => `${h.system_id}-${h.role_id}`}
          loading={q.loading}
          error={q.error}
          onRetry={() => void q.reload()}
          emptyTitle="No system access recorded"
          columns={[
            { key: 's', header: 'System', render: (h) => h.system_name },
            { key: 'r', header: 'Role', render: (h) => h.role_name ?? '' },
            { key: 'd', header: 'Since', render: (h) => (h.decided_at ? fmtDateShort(nptDateOf(h.decided_at)) : '') },
            { key: 'b', header: 'Approved by', render: (h) => h.decided_by_name ?? '' },
          ]}
        />
        {waiting.map((r) => (
          <Group key={r.id} justify="space-between" wrap="nowrap">
            <Group gap={8} wrap="nowrap">
              <StatusPill tone="warning" size="sm">
                Waiting
              </StatusPill>
              <Text size="sm">
                {ACCESS_ACTION[r.action]}: {what(r)}
                <Text span size="xs" c="dimmed">
                  {' '}
                  · {r.owner_name ? `with ${r.owner_name}` : 'with HR'}
                </Text>
              </Text>
            </Group>
            <Button size="compact-xs" variant="subtle" color="gray" onClick={() => withdraw(r)}>
              Withdraw
            </Button>
          </Group>
        ))}
      </Stack>
      {asking ? (
        <AccessRequestDrawer
          opened
          onClose={() => setAsking(null)}
          employeeId={employeeId}
          systems={systems.data}
          holds={holds}
          initial={asking}
          onDone={() => void q.reload()}
        />
      ) : null}
    </div>
  );
}
