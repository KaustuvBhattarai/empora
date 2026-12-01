import { ActionIcon, Badge, Button, Group, Menu, Paper, Progress, Stack, Text } from '@mantine/core';
import {
  IconBell,
  IconDots,
  IconDownload,
  IconEye,
  IconFileText,
  IconInfoCircle,
  IconPencil,
  IconSend,
  IconSignature,
  IconX,
} from '@tabler/icons-react';
import { esign, STATUS } from '../../api/esign';
import { StatusPill } from '../StatusBadge';
import { fmtDate, nptDateOf } from '../../lib/format';
import { isMyTurn, isOverdue, signerNames } from './signingFolders';

const ICON = { size: 16, stroke: 1.6 };

/**
 * One request on the Signing page: title, status, progress, who it is with, dates, and what this person can do with
 * it. A row on wide screens, a card on phones. `on` holds the handlers: sign, open, details, edit, send, remind, void.
 */
export function SigningRow({ r, phone, today, isHr, busy, on }) {
  const turn = isMyTurn(r);
  const manage = isHr && r.sent;
  const overdue = isOverdue(r, today);
  const st = STATUS[r.status];
  const pill = turn ? (
    <StatusPill tone="warning">Your turn</StatusPill>
  ) : r.status === 'sent' && r.me?.status === 'signed' ? (
    <StatusPill tone="info">You signed</StatusPill>
  ) : (
    <StatusPill tone={st?.tone}>{st?.label ?? r.status}</StatusPill>
  );

  const primary = turn ? (
    <Button size="xs" leftSection={<IconSignature {...ICON} />} onClick={() => on.sign(r)}>
      Sign
    </Button>
  ) : r.status === 'draft' && manage ? (
    <>
      <Button size="xs" variant="default" leftSection={<IconPencil {...ICON} />} onClick={() => on.edit(r)}>
        Edit draft
      </Button>
      <Button size="xs" leftSection={<IconSend {...ICON} />} loading={busy === `send:${r.id}`} onClick={() => on.send(r)}>
        Send
      </Button>
    </>
  ) : r.status === 'completed' ? (
    <Button component="a" href={esign.signedUrl(r.id, true)} size="xs" variant="light" leftSection={<IconDownload {...ICON} />}>
      Download signed
    </Button>
  ) : r.received ? (
    <Button size="xs" variant="default" leftSection={<IconEye {...ICON} />} onClick={() => on.open(r)}>
      Open
    </Button>
  ) : (
    <Button size="xs" variant="default" leftSection={<IconInfoCircle {...ICON} />} onClick={() => on.details(r)}>
      Details
    </Button>
  );

  const more = (
    <Menu position="bottom-end" withinPortal>
      <Menu.Target>
        <ActionIcon variant="subtle" color="gray" aria-label={`More for ${r.title}`} loading={busy === `remind:${r.id}`}>
          <IconDots {...ICON} />
        </ActionIcon>
      </Menu.Target>
      <Menu.Dropdown>
        {r.received && (turn || r.status === 'completed') ? (
          <Menu.Item leftSection={<IconEye {...ICON} />} onClick={() => on.open(r)}>
            Open
          </Menu.Item>
        ) : null}
        {manage && (r.received || r.status === 'completed') ? (
          <Menu.Item leftSection={<IconInfoCircle {...ICON} />} onClick={() => on.details(r)}>
            Details
          </Menu.Item>
        ) : null}
        {manage && r.status === 'draft' ? (
          <Menu.Item leftSection={<IconInfoCircle {...ICON} />} onClick={() => on.details(r)}>
            Details
          </Menu.Item>
        ) : null}
        <Menu.Item component="a" href={esign.originalUrl(r.id)} target="_blank" rel="noopener" leftSection={<IconFileText {...ICON} />}>
          Original PDF
        </Menu.Item>
        {manage && r.status === 'sent' ? (
          <Menu.Item leftSection={<IconBell {...ICON} />} onClick={() => on.remind(r)}>
            Remind
          </Menu.Item>
        ) : null}
        {manage && (r.status === 'draft' || r.status === 'sent') ? (
          <Menu.Item color="red" leftSection={<IconX {...ICON} />} onClick={() => on.void(r)}>
            Void
          </Menu.Item>
        ) : null}
      </Menu.Dropdown>
    </Menu>
  );

  const progress = (
    <Group gap={8} wrap="nowrap">
      <Progress value={r.total ? (100 * r.signed) / r.total : 0} w={phone ? 90 : 70} size="sm" color="green" aria-hidden />
      <Text size="xs" c="dimmed" style={{ whiteSpace: 'nowrap' }}>
        {r.signed} of {r.total} signed
      </Text>
    </Group>
  );

  const dates = (
    <Text size="xs" c="dimmed">
      {r.sentAt ? `Sent ${fmtDate(nptDateOf(r.sentAt))}` : r.createdAt ? `Created ${fmtDate(nptDateOf(r.createdAt))}` : ''}
      {r.dueOn ? (
        <Text span size="xs" c={overdue ? 'red' : 'dimmed'} fw={overdue ? 600 : undefined}>
          {` · ${overdue ? 'Overdue, was due' : 'Due'} ${fmtDate(r.dueOn)}`}
        </Text>
      ) : null}
    </Text>
  );

  const tags = isHr ? (
    <Group gap={4} wrap="nowrap">
      {r.received ? (
        <Badge size="xs" variant="light" color="gray">
          Received
        </Badge>
      ) : null}
      {r.sent ? (
        <Badge size="xs" variant="light" color="gray">
          Sent
        </Badge>
      ) : null}
    </Group>
  ) : null;

  const title = (
    <Text size="sm" fw={600} lineClamp={2} style={{ wordBreak: 'break-word' }}>
      {r.title}
    </Text>
  );
  const withWho = r.signers?.length ? (
    <Text size="xs" c="dimmed" lineClamp={1}>
      With {signerNames(r)}
    </Text>
  ) : null;

  if (phone)
    return (
      <Paper withBorder radius="md" p="sm" style={turn ? { borderColor: 'var(--mantine-color-orange-4)' } : undefined}>
        <Stack gap={6}>
          <Group justify="space-between" wrap="nowrap" align="flex-start" gap="xs">
            <div style={{ minWidth: 0 }}>{title}</div>
            {pill}
          </Group>
          {withWho}
          {progress}
          {dates}
          <Group justify="space-between" wrap="nowrap" gap="xs">
            {tags ?? <span />}
            <Group gap={4} wrap="nowrap">
              {primary}
              {more}
            </Group>
          </Group>
        </Stack>
      </Paper>
    );

  return (
    <Group
      wrap="nowrap"
      gap="md"
      px="md"
      py="sm"
      style={{
        borderBottom: '1px solid var(--mantine-color-default-border)',
        ...(turn ? { boxShadow: 'inset 3px 0 0 var(--mantine-color-orange-5)' } : null),
      }}
    >
      <Stack gap={2} style={{ flex: '1 1 auto', minWidth: 0 }}>
        <Group gap={8} wrap="nowrap">
          <div style={{ minWidth: 0 }}>{title}</div>
          {tags}
        </Group>
        {withWho}
        {dates}
      </Stack>
      <Stack gap={4} align="flex-start" style={{ flex: '0 0 150px' }}>
        {pill}
        {progress}
      </Stack>
      <Group gap={4} wrap="nowrap" justify="flex-end" style={{ flex: '0 0 auto' }}>
        {primary}
        {more}
      </Group>
    </Group>
  );
}
