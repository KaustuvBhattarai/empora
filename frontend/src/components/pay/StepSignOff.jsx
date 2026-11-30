import { Button, Group, Text } from '@mantine/core';
import { IconCircleCheck } from '@tabler/icons-react';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { toast } from '../../lib/toast';
import { signOffText } from './stepSignOff';

/**
 * A step's sign-off (PP-22, Rigo's Mark as Done): "Mark as done", then "Reviewed by <name>, <time>" with "Needs another
 * look". `steps` comes from GET /payroll/runs/:id/steps; `onChange` receives the new answer.
 */
export function StepSignOff({ runId, step, steps, open, disabled, onChange }) {
  const [busy, setBusy] = useState(false);
  const done = steps?.steps?.[step];
  const act = async (fn) => {
    setBusy(true);
    try {
      onChange(await fn(runId, step));
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  if (done) {
    return (
      <Group gap="xs" wrap="wrap">
        <IconCircleCheck size={16} stroke={1.6} />
        <Text size="sm" c="dimmed">
          {signOffText(done)}
        </Text>
        {open ? (
          <Button size="compact-sm" variant="subtle" loading={busy} onClick={() => act(payApi.reopenRunStep)}>
            Needs another look
          </Button>
        ) : null}
      </Group>
    );
  }
  if (!open) return null;
  return (
    <Button size="compact-sm" variant="default" loading={busy} disabled={disabled} onClick={() => act(payApi.signRunStep)}>
      Mark as done
    </Button>
  );
}
