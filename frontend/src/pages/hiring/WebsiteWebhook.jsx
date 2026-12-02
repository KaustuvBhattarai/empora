import { ActionIcon, Alert, Button, Code, Group, Stack, Text, Textarea } from '@mantine/core';
import { IconCopy } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { hiring } from '../../api/hiring';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { fmtDateShort } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

async function copy(text, what) {
  try {
    await navigator.clipboard.writeText(text);
    toast.ok(`${what} copied.`);
  } catch {
    toast.info(text, 'Copy this');
  }
}

/**
 * The company website shows the jobs published in Empora and sends the applications it receives back (careers
 * webhook): the two addresses, the key (shown once when made) and the websites allowed to call from a browser.
 */
export function WebsiteWebhook({ opened }) {
  const q = useQuery(() => hiring.webhook(), [opened], { enabled: opened });
  const [fresh, setFresh] = useState(null); // the key, just made (shown once)
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(null); // 'new' | 'off'
  const [sites, setSites] = useState('');
  const w = fresh ?? q.data?.webhook;
  const url = `${window.location.origin}/api/v1/public/careers/webhook`;
  const addresses = [
    { label: 'Show jobs (GET)', value: `${url}/jobs` },
    { label: 'Send applications (POST)', value: url },
  ];
  useEffect(() => {
    if (!opened) setFresh(null);
  }, [opened]);
  useEffect(() => {
    if (q.data?.webhook?.origins) setSites(q.data.webhook.origins.join('\n'));
  }, [q.data]);

  const saveSites = async () => {
    setBusy(true);
    try {
      const list = sites
        .split(/[\s,]+/)
        .map((x) => x.trim())
        .filter(Boolean);
      const r = await hiring.setWebhookOrigins(list);
      setSites(r.webhook.origins.join('\n'));
      toast.ok('Websites saved.');
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const make = async () => {
    setBusy(true);
    try {
      setFresh((await hiring.newWebhookKey()).webhook);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const turnOff = async () => {
    setBusy(true);
    try {
      await hiring.removeWebhookKey();
      setFresh(null);
      await q.reload?.();
      toast.ok('Turned off. The website can no longer send applications.');
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Stack gap="xs">
      <div>
        <Text fw={600} size="sm">
          Applications from your website
        </Text>
        <Text size="xs" c="dimmed">
          Your company website can show the jobs you publish here (for every company of the group) and send each application
          back. They appear under Hiring with the rest.
        </Text>
      </div>
      {addresses.map((a) => (
        <div key={a.label}>
          <Text size="xs" fw={500}>
            {a.label}
          </Text>
          <Group gap="xs" wrap="nowrap">
            <Code style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{a.value}</Code>
            <ActionIcon variant="subtle" aria-label={`Copy the address: ${a.label}`} onClick={() => copy(a.value, 'Address')}>
              <IconCopy size={16} />
            </ActionIcon>
          </Group>
        </div>
      ))}
      {fresh?.key ? (
        <Alert color="yellow" variant="light" title="Copy this key now: it is shown only once">
          <Group gap="xs" wrap="nowrap">
            <Code style={{ flex: 1, wordBreak: 'break-all' }}>{fresh.key}</Code>
            <ActionIcon variant="subtle" aria-label="Copy the key" onClick={() => copy(fresh.key, 'Key')}>
              <IconCopy size={16} />
            </ActionIcon>
          </Group>
          <Text size="xs" mt={6}>
            Give it to your website developer. Keep it on the website's server, never in the page, and send it as
            "Authorization: Bearer" on both addresses.
          </Text>
        </Alert>
      ) : null}
      <Textarea
        label="Websites allowed to send"
        description="One per line. * stands for any part of a name (preview addresses that change with each deploy)."
        autosize
        minRows={2}
        maxRows={6}
        value={sites}
        onChange={(e) => setSites(e.currentTarget.value)}
        onBlur={() => sites.trim() !== (q.data?.webhook?.origins ?? []).join('\n') && saveSites()}
      />
      <Group justify="space-between" wrap="wrap">
        <Text size="xs" c="dimmed">
          {w?.on
            ? `On, key ending ${w.hint}. ${w.received ?? 0} received${w.lastUsedAt ? `, last on ${fmtDateShort(w.lastUsedAt.slice(0, 10))}` : ''}.`
            : 'Off: no key yet.'}
        </Text>
        <Group gap="xs">
          {w?.on ? (
            <Button size="xs" variant="subtle" color="red" onClick={() => setConfirm('off')} disabled={busy}>
              Turn off
            </Button>
          ) : null}
          <Button size="xs" variant="light" onClick={() => (w?.on ? setConfirm('new') : make())} loading={busy}>
            {w?.on ? 'Make a new key' : 'Make a key'}
          </Button>
        </Group>
      </Group>
      <ConfirmDialog
        opened={confirm !== null}
        title={confirm === 'off' ? 'Turn off website applications?' : 'Make a new key?'}
        confirmLabel={confirm === 'off' ? 'Turn off' : 'Make a new key'}
        message={
          confirm === 'off'
            ? 'The website can no longer send applications until you make a key again.'
            : 'The old key stops working at once: the website must switch to the new one.'
        }
        onConfirm={confirm === 'off' ? turnOff : make}
        onClose={() => setConfirm(null)}
      />
    </Stack>
  );
}
