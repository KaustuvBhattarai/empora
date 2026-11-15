import { Alert, Anchor, Badge, Button, Code, Group, Modal, SimpleGrid, Stack, Text } from '@mantine/core';
import { IconCheck, IconExternalLink, IconLock } from '@tabler/icons-react';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { DataTable } from '../../components/DataTable';
import { Field } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { fmtAd } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const effective = (r) => (r.valid_to_ad ? `${fmtAd(r.valid_from_ad)} to ${fmtAd(r.valid_to_ad)}` : `From ${fmtAd(r.valid_from_ad)}`);

// How a version was approved (rule_version.approval_source).
const SOURCE = {
  user: 'Platform administrator',
  cli: 'Server operator (command line)',
  seed: 'Shipped with the release',
  migration: 'In force when approval became mandatory',
  legacy: 'Company HR, before platform approval',
};

/**
 * Versioned statutory rules: every rate and slab is a dated row; payslips record the versions they used. The rules are
 * shared by every company on the server, so only a platform administrator approves a version (never the one who
 * added it), and pay runs use approved versions only.
 */
export default function RulesPage() {
  const q = useQuery(() => payApi.rules(), []);
  const [view, setView] = useState(null);
  const pending = (q.data?.rules ?? []).filter((r) => !r.approved_at).length;
  return (
    <Stack gap="lg">
      <PageHeader
        title="Statutory rules"
        subtitle="Tax slabs, SSF rates and other legal values, each valid for a date range. Every pay run uses the approved version in force for its period; new fiscal-year values are added as new rows, never overwritten."
      />
      {pending > 0 ? (
        <Alert color="yellow" variant="light" title={`${pending} version${pending === 1 ? '' : 's'} waiting for approval`}>
          Pay runs ignore a version until it is approved.{' '}
          {q.data?.canManage
            ? 'A platform administrator other than the one who added it approves it here.'
            : 'These rules are shared by every company on this server: a platform administrator (group admin of the group that holds every company) or the server operator approves them.'}
        </Alert>
      ) : null}
      <DataTable
        rows={q.data?.rules ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRowClick={setView}
        emptyTitle="No rules loaded"
        emptyHint="Load the default statutory rules from Setup, then approve them here."
        columns={[
          {
            key: 'key',
            header: 'Rule',
            render: (r) => (
              <Group gap={6} wrap="nowrap">
                <Text size="sm" fw={500} ff="monospace">
                  {r.rule_key}
                </Text>
                {r.locked ? (
                  <Badge size="sm" variant="light" color="gray" leftSection={<IconLock size={12} stroke={1.6} />}>
                    Statutory
                  </Badge>
                ) : null}
              </Group>
            ),
          },
          {
            key: 'valid',
            header: 'Effective',
            render: (r) => (
              <Text size="sm" c="dimmed">
                {effective(r)}
              </Text>
            ),
          },
          {
            key: 'approved',
            header: 'Approval',
            render: (r) =>
              r.approved_at ? (
                <Text size="sm" c="dimmed" title={SOURCE[r.approval_source] ?? ''}>
                  {fmtAd(r.approved_at)}
                </Text>
              ) : (
                <StatusBadge status="pending" />
              ),
          },
          {
            key: 'src',
            header: 'Source',
            render: (r) =>
              r.source_url && /^https?:\/\//.test(r.source_url) ? (
                <Anchor
                  href={r.source_url}
                  target="_blank"
                  rel="noreferrer"
                  size="sm"
                  onClick={(e) => e.stopPropagation()}
                  style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}
                >
                  Open
                  <IconExternalLink size={14} stroke={1.6} />
                </Anchor>
              ) : r.source_url ? (
                <Text size="sm">{r.source_url}</Text>
              ) : (
                <Text size="sm" c="dimmed">
                  —
                </Text>
              ),
          },
          {
            key: 'a',
            header: '',
            align: 'right',
            render: (r) =>
              r.canApprove ? (
                <Button
                  size="xs"
                  variant="default"
                  leftSection={<IconCheck size={14} stroke={1.6} />}
                  onClick={async (e) => {
                    e.stopPropagation();
                    try {
                      await payApi.approveRule(r.id);
                      toast.ok('Rule approved.');
                      await q.reload();
                    } catch (err) {
                      toast.err(err);
                    }
                  }}
                >
                  Approve
                </Button>
              ) : null,
          },
        ]}
      />
      <Modal
        opened={!!view}
        onClose={() => setView(null)}
        title={
          <Text fw={600} ff="monospace">
            {view?.rule_key}
          </Text>
        }
        size="lg"
        centered
      >
        {view ? (
          <Stack gap="md">
            {view.note ? <Text size="sm">{view.note}</Text> : null}
            <SimpleGrid cols={{ base: 1, sm: 3 }}>
              <Field label="Effective">{effective(view)}</Field>
              <Field label="Approved">{view.approved_at ? fmtAd(view.approved_at) : 'Not yet'}</Field>
              <Field label="Jurisdiction">{view.jurisdiction}</Field>
              <Field label="Added by">{view.created_by_name ?? '—'}</Field>
              <Field label="Approved by">
                {view.approved_at ? (view.approved_by_name ?? SOURCE[view.approval_source] ?? '—') : '—'}
              </Field>
              <Field label="How">{view.approved_at ? (SOURCE[view.approval_source] ?? '—') : 'Waiting for approval'}</Field>
            </SimpleGrid>
            {view.approval_note ? (
              <Text size="xs" c="dimmed">
                {view.approval_note}
              </Text>
            ) : null}
            <Code block style={{ maxHeight: 400, overflow: 'auto' }}>
              {JSON.stringify(view.value, null, 2)}
            </Code>
          </Stack>
        ) : null}
      </Modal>
    </Stack>
  );
}
