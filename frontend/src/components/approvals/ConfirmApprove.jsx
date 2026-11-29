import { Button, Group, Modal, Stack, Text } from '@mantine/core';
import { IconCheck } from '@tabler/icons-react';
import { PersonAvatar } from '../people/PersonAvatar';
import { oneLine } from './describe';

/**
 * The confirm step after swiping a request right on a phone (a sheet there; Modals become bottom sheets on phones): a
 * swipe never decides by itself. Says whose request and what it asks, and whether it then goes on to another approver.
 */
export function ConfirmApprove({ item, person, busy, onConfirm, onClose }) {
  const name = item?.employee?.nameEn ?? 'Unknown employee';
  const later = item && item.totalSteps > item.step + 1;
  return (
    <Modal opened={!!item} onClose={busy ? () => undefined : onClose} title="Approve this request?" centered size="sm">
      {item ? (
        <Stack gap="lg">
          <Group gap="sm" wrap="nowrap" align="center">
            <PersonAvatar id={item.employee?.id} name={name} hasAvatar={person?.has_avatar} size={44} />
            <div style={{ minWidth: 0 }}>
              <Text fw={600} size="sm" style={{ overflowWrap: 'anywhere' }}>
                {name}
              </Text>
              <Text size="sm" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
                {oneLine(item)}
              </Text>
            </div>
          </Group>
          {later ? (
            <Text size="sm" c="dimmed">
              This is step {item.step + 1} of {item.totalSteps}; after you approve, it goes on to the next approver.
            </Text>
          ) : null}
          <Group grow gap="sm">
            <Button variant="default" onClick={onClose} disabled={busy}>
              Cancel
            </Button>
            <Button leftSection={<IconCheck size={16} stroke={1.8} />} loading={busy} onClick={onConfirm} data-autofocus>
              Approve
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}
