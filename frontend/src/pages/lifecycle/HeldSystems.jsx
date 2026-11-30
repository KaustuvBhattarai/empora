import { Button, Group, Text } from '@mantine/core';
import { useState } from 'react';
import { access as accessApi } from '../../api/access';
import { StatusPill } from '../../components/StatusBadge';
import { toast } from '../../lib/toast';

/** On an exit's "remove system access" task: what the person holds (the system access register, EV-28), and asking
 *  every owner to remove it. `canAsk`: HR, on a checklist in progress. */
export function HeldSystems({ task, canAsk, onChanged }) {
  const [busy, setBusy] = useState(false);
  const systems = task.systems ?? [];
  if (!Array.isArray(task.systems)) return null;
  if (!systems.length)
    return (
      <Text size="xs" c="dimmed">
        Holds no system access in the register.
      </Text>
    );
  const open = systems.filter((s) => !s.removal_asked).length;
  const ask = async () => {
    setBusy(true);
    try {
      const r = await accessApi.revokeAll(task.employee_id, { reason: 'Leaving the company' });
      toast.ok(`${r.ids.length} ${r.ids.length === 1 ? 'removal' : 'removals'} sent to the system owners.`);
      onChanged();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Group gap={6} wrap="wrap">
      {systems.map((s) => (
        <StatusPill key={`${s.system_id}-${s.role_id}`} tone={s.removal_asked ? 'warning' : 'neutral'} size="sm">
          {s.role_name ? `${s.system_name} as ${s.role_name}` : s.system_name}
          {s.removal_asked ? ', removal asked' : ''}
        </StatusPill>
      ))}
      {canAsk && open ? (
        <Button size="compact-xs" variant="light" loading={busy} onClick={ask}>
          Ask the owners to remove {open === 1 ? 'it' : `all ${open}`}
        </Button>
      ) : null}
    </Group>
  );
}
