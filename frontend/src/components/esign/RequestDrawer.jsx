import { Alert, Button, Divider, Group, Modal, Paper, Stack, Text, Textarea, Timeline } from '@mantine/core';
import { IconBell, IconCircleCheck, IconDownload, IconFileText, IconLink, IconSend, IconShieldCheck, IconX } from '@tabler/icons-react';
import { useState } from 'react';
import { esign, SIGNER_STATUS, STATUS } from '../../api/esign';
import { ErrorState } from '../feedback';
import { Drawer } from '../Panel';
import { StatusPill } from '../StatusBadge';
import { fmtDate, fmtTime, nptDateOf } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const ICON = { size: 16, stroke: 1.6 };

const when = (ts) => (ts ? `${fmtDate(nptDateOf(ts))} ${fmtTime(ts)}` : '—');

/** The address a signer opens a request at (after signing in). */
export const signingLink = (id) => `${window.location.origin}/me/profile/sign?doc=${id}`;

/** HR: one request: progress, signers, actions, verification and the audit trail. */
export function RequestDrawer({ id, onClose, onChanged, onEdit }) {
  const q = useQuery(() => (id ? esign.get(id) : Promise.resolve(null)), [id]);
  const ev = useQuery(() => (id ? esign.events(id) : Promise.resolve(null)), [id]);
  const [verify, setVerify] = useState(null);
  const [voiding, setVoiding] = useState(false);
  const [busy, setBusy] = useState(null);
  const r = q.data?.request;

  const act = async (name, fn, ok) => {
    setBusy(name);
    try {
      await fn();
      if (ok) toast.ok(ok);
      await Promise.all([q.reload(), ev.reload(), onChanged()]);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(null);
    }
  };

  return (
    <Drawer
      opened={!!id}
      onClose={() => {
        setVerify(null);
        onClose();
      }}
      size="lg"
      title={<Text fw={700}>{r?.title ?? 'Document'}</Text>}
    >
      {q.error ? <ErrorState error={q.errorDetail ?? q.error} onRetry={q.reload} compact /> : null}
      {r ? (
        <Stack gap="md">
          <Group gap="xs">
            <StatusPill tone={STATUS[r.status]?.tone}>{STATUS[r.status]?.label ?? r.status}</StatusPill>
            <Text size="sm" c="dimmed">
              {r.signed} of {r.total} signed · {r.sequential ? 'in order' : 'any order'}
              {r.dueOn ? ` · due ${fmtDate(r.dueOn)}` : ''}
            </Text>
          </Group>
          {r.message ? (
            <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
              {r.message}
            </Text>
          ) : null}
          {r.voidReason ? <Alert color="gray">Voided: {r.voidReason}</Alert> : null}

          <Group gap="xs">
            <Button
              component="a"
              href={esign.originalUrl(r.id)}
              target="_blank"
              rel="noopener"
              variant="default"
              size="xs"
              leftSection={<IconFileText {...ICON} />}
            >
              Original
            </Button>
            {r.status === 'completed' ? (
              <Button component="a" href={esign.signedUrl(r.id, true)} size="xs" leftSection={<IconDownload {...ICON} />}>
                Signed PDF
              </Button>
            ) : null}
            {r.status === 'draft' ? (
              <>
                <Button size="xs" variant="default" onClick={() => onEdit(r)}>
                  Edit
                </Button>
                <Button
                  size="xs"
                  leftSection={<IconSend {...ICON} />}
                  loading={busy === 'send'}
                  onClick={() => act('send', () => esign.send(r.id), 'Sent for signing.')}
                >
                  Send
                </Button>
              </>
            ) : null}
            {r.status === 'sent' ? (
              <Button
                size="xs"
                variant="default"
                leftSection={<IconLink {...ICON} />}
                onClick={() =>
                  navigator.clipboard
                    .writeText(signingLink(r.id))
                    .then(() => toast.ok('Signing link copied. Signers open it after signing in.'))
                    .catch(() => toast.err(new Error('Could not copy the link.')))
                }
              >
                Copy signing link
              </Button>
            ) : null}
            {r.status === 'sent' ? (
              <Button
                size="xs"
                variant="default"
                leftSection={<IconBell {...ICON} />}
                loading={busy === 'remind'}
                onClick={() => act('remind', () => esign.remind(r.id), 'Reminder sent.')}
              >
                Remind
              </Button>
            ) : null}
            {r.status === 'draft' || r.status === 'sent' ? (
              <Button size="xs" variant="subtle" color="red" leftSection={<IconX {...ICON} />} onClick={() => setVoiding(true)}>
                Void
              </Button>
            ) : null}
            {r.status === 'completed' ? (
              <Button
                size="xs"
                variant="subtle"
                leftSection={<IconShieldCheck {...ICON} />}
                loading={busy === 'verify'}
                onClick={async () => {
                  setBusy('verify');
                  try {
                    setVerify(await esign.verify(r.id));
                  } catch (e) {
                    toast.err(e, 'Not checked');
                  } finally {
                    setBusy(null);
                  }
                }}
              >
                Verify
              </Button>
            ) : null}
          </Group>

          {verify ? <VerifyResult v={verify} /> : null}

          <Divider label="Signers" labelPosition="left" />
          <Stack gap={6}>
            {r.signers.map((s, i) => (
              <Paper key={s.id} withBorder p="xs" radius="md">
                <Group justify="space-between" wrap="nowrap">
                  <div style={{ minWidth: 0 }}>
                    <Text size="sm" fw={600}>
                      {r.sequential ? `${i + 1}. ` : ''}
                      {s.name}
                    </Text>
                    <Text size="xs" c="dimmed">
                      {s.signedAt ? `Signed ${when(s.signedAt)}` : s.viewedAt ? `Opened ${when(s.viewedAt)}` : 'Not opened yet'}
                      {s.declineReason ? ` · "${s.declineReason}"` : ''}
                    </Text>
                  </div>
                  <StatusPill tone={s.myTurn ? 'info' : SIGNER_STATUS[s.status]?.tone}>
                    {s.myTurn ? 'Their turn' : (SIGNER_STATUS[s.status]?.label ?? s.status)}
                  </StatusPill>
                </Group>
              </Paper>
            ))}
          </Stack>

          <Divider label="Audit trail" labelPosition="left" />
          <Timeline bulletSize={14} lineWidth={2}>
            {(ev.data?.events ?? []).map((e, i) => (
              <Timeline.Item key={i} title={<Text size="sm">{eventText(e)}</Text>}>
                <Text size="xs" c="dimmed">
                  {when(e.at)}
                  {e.ip ? ` · ${e.ip}` : ''}
                </Text>
              </Timeline.Item>
            ))}
          </Timeline>
        </Stack>
      ) : null}

      <VoidModal
        opened={voiding}
        onClose={() => setVoiding(false)}
        busy={busy === 'void'}
        onVoid={(reason) => act('void', () => esign.void(r.id, reason), 'Voided.').then(() => setVoiding(false))}
      />
    </Drawer>
  );
}

/** Asks why before voiding; `onVoid(reason)` does it. */
export function VoidModal({ opened, onClose, onVoid, busy }) {
  const [reason, setReason] = useState('');
  return (
    <Modal opened={opened} onClose={onClose} title="Void this document?" centered>
      <Stack>
        <Text size="sm">Signers can no longer sign it. Signatures already given stay on record.</Text>
        <Textarea label="Reason" required value={reason} onChange={(e) => setReason(e.currentTarget.value)} maxLength={500} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button
            color="red"
            disabled={!reason.trim()}
            loading={busy}
            onClick={async () => {
              await onVoid(reason.trim());
              setReason('');
            }}
          >
            Void
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function eventText(e) {
  const who = e.signer || e.actor || 'Empora';
  switch (e.kind) {
    case 'created':
      return `${who} created the request`;
    case 'updated':
      return `${who} edited the draft`;
    case 'sent':
      return `${who} sent it for signing`;
    case 'viewed':
      return `${who} opened it`;
    case 'signed':
      return `${who} signed`;
    case 'declined':
      return `${who} declined${e.detail?.reason ? `: "${e.detail.reason}"` : ''}`;
    case 'reminded':
      return `${who} sent a reminder`;
    case 'voided':
      return `${who} voided it${e.detail?.reason ? `: "${e.detail.reason}"` : ''}`;
    case 'completed':
      return 'Everyone signed; the signed PDF was created';
    default:
      return e.kind;
  }
}

function VerifyResult({ v }) {
  const ok =
    v.signedSha256Matches &&
    v.originalPreserved &&
    (v.pdfSignatures ?? []).every((s) => s.intact) &&
    v.signers.every((s) => s.approval === 'valid');
  return (
    <Alert
      color={ok ? 'green' : 'red'}
      icon={ok ? <IconCircleCheck size={18} /> : <IconX size={18} />}
      title={ok ? 'All checks passed' : 'A check failed'}
    >
      <Stack gap={2}>
        <Text size="xs">Stored signed PDF unchanged: {v.signedSha256Matches ? 'yes' : 'NO'}</Text>
        <Text size="xs">Original document preserved inside it: {v.originalPreserved ? 'yes' : 'NO'}</Text>
        {(v.pdfSignatures ?? []).map((s) => (
          <Text size="xs" key={s.field}>
            PDF signature {s.field}: {s.intact ? 'intact' : 'BROKEN'}
          </Text>
        ))}
        {v.signers.map((s) => (
          <Text size="xs" key={s.name}>
            {s.name}: approval signature {s.approval}
          </Text>
        ))}
        {v.certificate ? (
          <Text size="xs" c="dimmed">
            Certificate: {v.certificate.subject} ({v.certificate.source === 'derived' ? 'Empora self-signed' : 'configured certificate'})
          </Text>
        ) : null}
      </Stack>
    </Alert>
  );
}
