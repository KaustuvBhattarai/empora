import { Button, Group, Modal, Stack, Text, Textarea } from '@mantine/core';
import { IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { attendance as attApi } from '../../api';
import { fmtTime } from '../../lib/format';
import { toast } from '../../lib/toast';

/**
 * RigoHR's Delete attendance (AT-24): "Remove punch" for one counted punch, with a reason. The punch is kept and marked
 * as removed, and the day is calculated again; past the daily limits for attendance entered by hand it waits for a
 * second HR user. `onDone` runs after a removal (or a request) so the lists reload.
 */
export function RemovePunch({ punch, onDone }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true);
    try {
      const r = await attApi.voidPunch(punch.id, reason.trim());
      toast.ok(r?.pending ? r.message : `The ${fmtTime(punch.punched_at)} punch is removed and the day calculated again.`);
      setOpen(false);
      setReason('');
      onDone?.();
    } catch (e) {
      toast.err(e, 'Not removed');
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button
        size="compact-xs"
        variant="subtle"
        color="gray"
        leftSection={<IconTrash size={14} stroke={1.6} />}
        onClick={() => setOpen(true)}
        aria-label={`Remove the ${fmtTime(punch.punched_at)} punch`}
      >
        Remove
      </Button>
      <Modal opened={open} onClose={() => setOpen(false)} title="Remove punch" centered>
        <Stack>
          <Text size="sm">
            The {fmtTime(punch.punched_at)} punch stops counting and the day is calculated again. It stays in the day&apos;s list and the
            punch audit, marked as removed, with your reason.
          </Text>
          <Textarea label="Reason" value={reason} onChange={(e) => setReason(e.currentTarget.value)} autosize minRows={2} required />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button color="red" onClick={submit} loading={busy} disabled={reason.trim().length < 3}>
              Remove punch
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}
