import { Button, Group, Modal, Paper, Stack, Text } from '@mantine/core';
import { IconFileDescription, IconMailPlus } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Navigate, useSearchParams } from 'react-router-dom';
import { documents as docsApi, nptDateOf } from '../../api/documents';
import { useAuth } from '../../auth/AuthProvider';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { EmptyState } from '../../components/EmptyState';
import { SectionTitle } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { fmtDate } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { EmployeeDocuments } from './EmployeeDocuments';
import { LetterTable, RequestLetterDrawer, RequestList } from './Letters';

const ICON = { size: 16, stroke: 1.6 };

/** A page resource, to read in place (EV-27). */
function PageReader({ policy, onClose }) {
  const q = useQuery(() => (policy ? docsApi.policy(policy.id) : Promise.resolve(null)), [policy?.id]);
  return (
    <Modal opened={!!policy} onClose={onClose} title={policy?.title ?? ''} size="xl" centered>
      {q.data?.policy ? (
        <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
          {q.data.policy.body}
        </Text>
      ) : (
        <Text size="sm" c="dimmed">
          Loading…
        </Text>
      )}
    </Modal>
  );
}

/** Organization resources addressed to me: open, read, acknowledge. Unacknowledged ones come first. */
export function MyPolicies() {
  const q = useQuery(() => docsApi.policies(), []);
  const [busy, setBusy] = useState(null);
  const [opened, setOpened] = useState(new Set());
  const [reading, setReading] = useState(null);
  // ?resource=<id> (an onboarding task's link) opens that resource.
  const [params] = useSearchParams();
  const wanted = params.get('resource');
  const list = [...(q.data?.policies ?? [])].sort(
    (a, b) => Number(!!a.my_ack_at || !a.requires_ack) - Number(!!b.my_ack_at || !b.requires_ack),
  );
  const target = wanted ? list.find((p) => p.id === wanted) : null;
  useEffect(() => {
    if (!target) return;
    document.getElementById(`resource-${target.id}`)?.scrollIntoView({ block: 'center' });
    if (target.kind === 'page') {
      setReading(target);
      setOpened((s) => new Set(s).add(target.id));
    }
  }, [target?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!list.length)
    return q.loading ? null : <EmptyState title="Nothing shared with you yet" hint="Policies and documents the company shares with you appear here." />;
  const ack = async (p) => {
    setBusy(p.id);
    try {
      await docsApi.acknowledge(p.id);
      toast.ok(`Thanks, ${p.title} acknowledged.`);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(null);
    }
  };
  const pending = list.filter((p) => p.requires_ack && !p.my_ack_at).length;
  return (
    <div>
      <SectionTitle {...(pending ? { hint: `${pending} waiting for you to read and acknowledge` } : {})}>Company policies</SectionTitle>
      <Stack gap="xs">
        {list.map((p) => (
          <Paper
            key={p.id}
            id={`resource-${p.id}`}
            withBorder
            radius="md"
            p="sm"
            style={p.requires_ack && !p.my_ack_at ? { borderColor: 'var(--mantine-color-orange-4)' } : undefined}
          >
            <Group justify="space-between" wrap="wrap" gap="xs">
              <Group gap={10} wrap="nowrap" style={{ minWidth: 0 }}>
                <IconFileDescription size={22} stroke={1.5} color="var(--hj-hydro)" />
                <div style={{ minWidth: 0 }}>
                  <Text size="sm" fw={600}>
                    {p.title}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {p.category_name ? `${p.category_name} · ` : ''}Published {fmtDate(nptDateOf(p.published_at))}
                    {p.description ? ` · ${p.description}` : ''}
                  </Text>
                  {p.ack_text && p.requires_ack && !p.my_ack_at ? (
                    <Text size="xs" mt={4}>
                      {p.ack_text}
                    </Text>
                  ) : null}
                </div>
              </Group>
              <Group gap={6}>
                {p.kind === 'page' ? (
                  <Button
                    size="compact-sm"
                    variant="default"
                    onClick={() => {
                      setReading(p);
                      setOpened((s) => new Set(s).add(p.id));
                    }}
                  >
                    Read
                  </Button>
                ) : (
                  <Button
                    size="compact-sm"
                    variant="default"
                    component="a"
                    href={docsApi.policyUrl(p.id)}
                    target="_blank"
                    rel="noopener"
                    onClick={() => setOpened((s) => new Set(s).add(p.id))}
                  >
                    Read
                  </Button>
                )}
                {p.my_ack_at ? (
                  <StatusPill tone="success">Acknowledged {fmtDate(nptDateOf(p.my_ack_at))}</StatusPill>
                ) : p.requires_ack ? (
                  <Button
                    size="compact-sm"
                    loading={busy === p.id}
                    disabled={!opened.has(p.id)}
                    title={opened.has(p.id) ? 'Confirm you have read it' : 'Open the document first'}
                    onClick={() => ack(p)}
                  >
                    I have read this
                  </Button>
                ) : null}
              </Group>
            </Group>
          </Paper>
        ))}
      </Stack>
      <PageReader policy={reading} onClose={() => setReading(null)} />
    </div>
  );
}

/** Documents → My documents: my documents, letters from HR and letter requests. Company policies are under
 * Documents → Company documents (SharedDocumentsPage). */
export default function MyDocumentsPage() {
  const { user } = useAuth();
  // Links to a company resource (onboarding tasks, e-mails: /me/profile/documents?resource=<id>) now open it under
  // Company documents.
  const [params] = useSearchParams();
  const letters = useQuery(() => docsApi.letters(), []);
  const reqs = useQuery(() => docsApi.requests(), []);
  const [asking, setAsking] = useState(false);
  const [cancelling, setCancelling] = useState(null);
  const open = (reqs.data?.requests ?? [])
    .filter((r) => r.status === 'pending' || r.status === 'approved' || r.status === 'rejected')
    .slice(0, 6);
  if (params.get('resource')) return <Navigate to={`/me/profile/documents/shared?${params.toString()}`} replace />;
  return (
    <Stack gap="xl">
      <div>
        <SectionTitle>My documents</SectionTitle>
        <EmployeeDocuments employeeId={user?.employeeId ?? null} mode="self" />
      </div>
      <div>
        <SectionTitle
          actions={
            <Button size="xs" variant="light" leftSection={<IconMailPlus {...ICON} />} onClick={() => setAsking(true)}>
              Request a letter
            </Button>
          }
        >
          Letters from HR
        </SectionTitle>
        <Stack gap="md">
          {open.length ? <RequestList requests={open} onCancel={(r) => setCancelling(r)} /> : null}
          <LetterTable letters={letters.data?.letters ?? []} loading={letters.loading} error={letters.error} />
        </Stack>
      </div>
      <RequestLetterDrawer
        opened={asking}
        onClose={() => setAsking(false)}
        onDone={() => {
          void reqs.reload();
        }}
      />
      <ConfirmDialog
        opened={!!cancelling}
        title="Cancel request?"
        confirmLabel="Cancel request"
        message={cancelling ? `Your request for a ${cancelling.template_name.toLowerCase()} will be withdrawn.` : ''}
        onConfirm={async () => {
          if (!cancelling) return;
          try {
            await docsApi.cancelRequest(cancelling.id);
            toast.ok('Request cancelled.');
            await reqs.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
        onClose={() => setCancelling(null)}
      />
    </Stack>
  );
}
