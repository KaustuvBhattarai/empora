import { Alert, Anchor, Badge, Button, Code, Group, Modal, Select, SimpleGrid, Stack, Text, Textarea, TextInput } from '@mantine/core';
import { IconCheck, IconExternalLink, IconLock, IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { adToBs } from '../../lib/bs-calendar';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { Field } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { fmtAd } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const pad = (n) => String(n).padStart(2, '0');
// The BS date of an AD 'YYYY-MM-DD' as 'YYYY-MM-DD', or null outside the calendar.
const bsOf = (ad) => {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(ad ?? '')) return null;
  try {
    const b = adToBs(ad);
    return `${b.year}-${pad(b.month)}-${pad(b.day)}`;
  } catch {
    return null;
  }
};

/**
 * A platform administrator proposes a new version of a rule: dated, with the value as JSON and the official source. It
 * is pending until another platform administrator approves it; the server checks the value has the shape payroll uses.
 */
function NewVersionModal({ draft, rules, onClose, onSaved }) {
  const [f, setF] = useState(draft);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const set = (k, v) => setF((x) => ({ ...x, [k]: v }));
  const keys = [...new Set(rules.map((r) => r.rule_key))].sort();
  const versions = rules.filter((r) => r.rule_key === f.ruleKey).sort((a, b) => a.valid_from_ad.localeCompare(b.valid_from_ad));
  const pickKey = (k) => {
    const latest = rules.filter((r) => r.rule_key === k && r.approved_at).sort((a, b) => b.valid_from_ad.localeCompare(a.valid_from_ad))[0];
    setF((x) => ({ ...x, ruleKey: k, value: latest ? JSON.stringify(latest.value, null, 2) : '', supersedesId: latest?.id ?? null }));
  };
  const fromBs = bsOf(f.validFromAd);
  const toBs = f.validToAd ? bsOf(f.validToAd) : null;
  const save = async () => {
    let value;
    try {
      value = JSON.parse(f.value);
    } catch {
      setError('The value is not valid JSON.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await payApi.createRule({
        ruleKey: f.ruleKey,
        validFromAd: f.validFromAd,
        validFromBs: fromBs,
        ...(f.validToAd ? { validToAd: f.validToAd, validToBs: toBs } : {}),
        value,
        sourceUrl: f.sourceUrl.trim(),
        ...(f.note.trim() ? { note: f.note.trim() } : {}),
        ...(f.supersedesId ? { supersedesId: f.supersedesId } : {}),
      });
      toast.ok('Version added. Payroll uses it once another platform administrator approves it.');
      onSaved();
    } catch (e) {
      setError(e?.message ?? String(e));
    } finally {
      setBusy(false);
    }
  };
  const ready = f.ruleKey && fromBs && (!f.validToAd || toBs) && /^https?:\/\/\S+$/.test(f.sourceUrl.trim()) && f.value.trim();
  return (
    <Modal opened onClose={onClose} title="New rule version" size="lg" centered>
      <Stack>
        <Text size="sm" c="dimmed">
          Enter the value exactly as the official text gives it and link that text. Nothing changes until another platform administrator
          approves the version; pay runs then use it for periods from its start date.
        </Text>
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <Select label="Rule" data={keys} value={f.ruleKey} onChange={(k) => k && pickKey(k)} searchable allowDeselect={false} required />
          <Select
            label="Replaces"
            description="Closed the day before this one starts, once approved."
            data={versions.map((v) => ({ value: v.id, label: `${effective(v)}${v.approved_at ? '' : ' (pending)'}` }))}
            value={f.supersedesId}
            onChange={(v) => set('supersedesId', v)}
            clearable
            placeholder="Nothing"
          />
          {/* Picked in the Nepali calendar like every other date (UX-017: these were AD-only browser fields). */}
          <DateField
            label="Starts"
            required
            value={f.validFromAd || null}
            onChange={(v) => set('validFromAd', v ?? '')}
            description={f.validFromAd ? `AD ${f.validFromAd}` : 'The first day the rule applies'}
          />
          <DateField
            label="Ends"
            value={f.validToAd || null}
            onChange={(v) => set('validToAd', v ?? '')}
            {...(f.validFromAd ? { minDate: f.validFromAd } : {})}
            description={f.validToAd ? `AD ${f.validToAd}` : 'Leave empty while in force'}
          />
        </SimpleGrid>
        <Textarea
          label="Value (JSON)"
          description="Starts as the value in force; change only what the new text changes."
          autosize
          minRows={6}
          maxRows={16}
          styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)', fontSize: 12 } }}
          value={f.value}
          onChange={(e) => set('value', e.currentTarget.value)}
          required
        />
        <TextInput
          label="Source"
          description="A link to the official text (gazette, Act, IRD or SSF notice)."
          placeholder="https://"
          value={f.sourceUrl}
          onChange={(e) => set('sourceUrl', e.currentTarget.value)}
          required
        />
        <TextInput
          label="Note"
          maxLength={500}
          value={f.note}
          onChange={(e) => set('note', e.currentTarget.value)}
          placeholder="Optional"
        />
        {error ? (
          <Alert color="red" variant="light">
            {error}
          </Alert>
        ) : null}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!ready} onClick={save}>
            Add version
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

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
  const [draft, setDraft] = useState(null);
  const pending = (q.data?.rules ?? []).filter((r) => !r.approved_at).length;
  // A new version prefilled from an existing one (its key, value and the version it replaces), or empty.
  const propose = (from) =>
    setDraft({
      ruleKey: from?.rule_key ?? null,
      value: from ? JSON.stringify(from.value, null, 2) : '',
      supersedesId: from?.id ?? null,
      validFromAd: '',
      validToAd: '',
      sourceUrl: '',
      note: '',
    });
  return (
    <Stack gap="lg">
      <PageHeader
        title="Statutory rules"
        subtitle="Tax slabs, SSF rates and other legal values, each valid for a date range. Every pay run uses the approved version in force for its period; new fiscal-year values are added as new rows, never overwritten."
        actions={
          q.data?.canManage ? (
            <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => propose(null)}>
              New version
            </Button>
          ) : null
        }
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
              <Field label="Approved by">{view.approved_at ? (view.approved_by_name ?? SOURCE[view.approval_source] ?? '—') : '—'}</Field>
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
            {q.data?.canManage ? (
              <Group justify="flex-end">
                <Button
                  variant="default"
                  leftSection={<IconPlus size={16} stroke={1.6} />}
                  onClick={() => {
                    propose(view);
                    setView(null);
                  }}
                >
                  New version from this
                </Button>
              </Group>
            ) : null}
          </Stack>
        ) : null}
      </Modal>
      {draft ? (
        <NewVersionModal
          draft={draft}
          rules={q.data?.rules ?? []}
          onClose={() => setDraft(null)}
          onSaved={async () => {
            setDraft(null);
            await q.reload();
          }}
        />
      ) : null}
    </Stack>
  );
}
