import { Alert, Button, Group, Modal, Stack, Text, Textarea } from '@mantine/core';
import { IconCheck, IconClockHour4, IconX } from '@tabler/icons-react';
import { useState } from 'react';
import { workflow as wfApi } from '../../api';
import { people } from '../../api/people';
import { relativeTime } from '../../lib/format';
import { toast } from '../../lib/toast';
import { ChangeList } from './ChangeList';

/**
 * An HR action waiting for a second HR user (a disciplinary decision, a calibration override): what was proposed and
 * by whom. The HR user who proposed it can only withdraw it; another HR user approves or declines it here or in
 * Approvals. `pending` is {requestId, instanceId, requestedBy, requestedAt, changes, mine, note?}.
 */
export function PendingHrAction({ pending, title = 'Waiting for a second HR approval', onDone }) {
  const [busy, setBusy] = useState(false);
  const [declining, setDeclining] = useState(false);
  const [reason, setReason] = useState('');
  const run = async (fn, msg) => {
    setBusy(true);
    try {
      await fn();
      toast.ok(msg);
      setDeclining(false);
      await onDone?.();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Alert color="yellow" variant="light" icon={<IconClockHour4 size={18} stroke={1.6} />} title={title}>
      <Stack gap="xs">
        <Text size="xs" c="dimmed">
          Proposed by {pending.mine ? 'you' : (pending.requestedBy ?? 'another HR user')}
          {pending.requestedAt ? `, ${relativeTime(pending.requestedAt)}` : ''}. Nothing changes until another HR user approves it.
        </Text>
        <ChangeList changes={pending.changes ?? []} />
        {pending.note ? (
          <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
            {pending.note}
          </Text>
        ) : null}
        <Group justify="flex-end" gap="xs">
          {pending.mine ? (
            <Button
              size="xs"
              variant="default"
              loading={busy}
              onClick={() => run(() => people.cancelRequest(pending.requestId), 'Proposal withdrawn.')}
            >
              Withdraw my proposal
            </Button>
          ) : pending.instanceId ? (
            <>
              <Button
                size="xs"
                variant="default"
                color="red"
                leftSection={<IconX size={14} stroke={1.6} />}
                disabled={busy}
                onClick={() => setDeclining(true)}
              >
                Decline
              </Button>
              <Button
                size="xs"
                leftSection={<IconCheck size={14} stroke={1.6} />}
                loading={busy}
                onClick={() => run(() => wfApi.approve(pending.instanceId), 'Approved and applied.')}
              >
                Approve and apply
              </Button>
            </>
          ) : null}
        </Group>
      </Stack>
      <Modal opened={declining} onClose={() => setDeclining(false)} title="Decline this proposal?" centered>
        <Stack>
          <Textarea
            label="Reason"
            description="The HR user who proposed it sees this."
            required
            autosize
            minRows={2}
            value={reason}
            onChange={(e) => setReason(e.currentTarget.value)}
            data-autofocus
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setDeclining(false)}>
              Cancel
            </Button>
            <Button
              color="red"
              loading={busy}
              disabled={!reason.trim()}
              onClick={() => run(() => wfApi.reject(pending.instanceId, reason.trim()), 'Declined. The proposer has been told why.')}
            >
              Decline
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Alert>
  );
}
