import { Anchor, Button, Group, ScrollArea, SegmentedControl, Select, Stack, Text, TextInput } from '@mantine/core';
import { IconCheck, IconFilePlus, IconSearch } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { settings as settingsApi } from '../../api';
import { documents as docsApi } from '../../api/documents';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { StatusPill } from '../../components/StatusBadge';
import { fmtDate } from '../../lib/format';
import { EVENT_KINDS } from '../../lib/letterTemplates';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { IssueLetterDrawer } from './Letters';

const ICON = { size: 16, stroke: 1.6 };
// RigoHR's states of an event letter.
const STATES = [
  { value: 'pending', label: 'Not processed' },
  { value: 'processed', label: 'Processed' },
  { value: 'all', label: 'All' },
];

/** "Designation: Officer → Supervisor" lines of an event. */
function Changes({ changes }) {
  if (!changes?.length) return <Text size="sm">—</Text>;
  return (
    <Stack gap={0}>
      {changes.map((c) => (
        <Text key={c.label} size="xs">
          <Text span c="dimmed" size="xs">
            {c.label}:
          </Text>{' '}
          {c.from ? `${c.from} → ` : ''}
          {c.to ?? '—'}
        </Text>
      ))}
    </Stack>
  );
}

/**
 * Documents › Letters › Event letters (EV-17), as RigoHR's Employee Event Letters: applied career events whose kind
 * has a letter template, Not processed until HR generates the letter or marks them processed. A letter is generated
 * only when HR presses Generate.
 */
export function EventLettersPanel() {
  const [f, setFilters] = useUrlFilters({ state: 'pending', kind: '', from: '', to: '', branchId: '', orgUnitId: '', q: '' });
  const [search, setSearch] = useState(f.q);
  useEffect(() => {
    const t = setTimeout(() => {
      if (search.trim() !== f.q.trim()) setFilters({ q: search.trim() });
    }, 300);
    return () => clearTimeout(t);
  }, [search]); // eslint-disable-line react-hooks/exhaustive-deps
  const query = { state: f.state, kind: f.kind, from: f.from, to: f.to, branchId: f.branchId, orgUnitId: f.orgUnitId, q: f.q };
  const q = useQuery(() => docsApi.eventLetters(query), [JSON.stringify(query)]);
  const branches = useQuery(() => settingsApi.branches(), []);
  const units = useQuery(() => settingsApi.orgUnits(), []);
  const [selected, setSelected] = useState(new Set());
  const [issuing, setIssuing] = useState(null);
  const [marking, setMarking] = useState(false);
  useEffect(() => setSelected(new Set()), [q.data]);

  const counts = q.data?.counts ?? {};
  const kinds = q.data?.kinds ?? [];
  const markProcessed = async () => {
    try {
      const r = await docsApi.markEventLettersProcessed([...selected]);
      toast.ok(r.count === 1 ? 'One event marked as processed.' : `${r.count} events marked as processed.`);
      setMarking(false);
      void q.reload();
    } catch (e) {
      toast.err(e);
    }
  };

  return (
    <Stack gap="md">
      <ScrollArea type="never">
        <SegmentedControl
          value={f.state}
          onChange={(v) => setFilters({ state: v })}
          data={STATES.map((s) => ({
            value: s.value,
            label: s.value === 'all' ? s.label : `${s.label} ${counts[s.value] ?? ''}`.trim(),
          }))}
        />
      </ScrollArea>
      <Group gap="sm" align="flex-end" wrap="wrap">
        <TextInput
          leftSection={<IconSearch {...ICON} />}
          placeholder="Search by employee"
          aria-label="Search events"
          value={search}
          onChange={(e) => setSearch(e.currentTarget.value)}
          w={{ base: '100%', sm: 220 }}
        />
        <Select
          label="Event"
          placeholder="All events"
          clearable
          w={200}
          data={kinds.length ? kinds : EVENT_KINDS}
          value={f.kind || null}
          onChange={(v) => setFilters({ kind: v ?? '' })}
        />
        <DateField label="From" value={f.from || null} onChange={(v) => setFilters({ from: v ?? '' })} w={170} />
        <DateField label="To" value={f.to || null} onChange={(v) => setFilters({ to: v ?? '' })} w={170} />
        <Select
          label="Branch"
          placeholder="All branches"
          clearable
          searchable
          w={180}
          data={(branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
          value={f.branchId || null}
          onChange={(v) => setFilters({ branchId: v ?? '' })}
        />
        <Select
          label="Department"
          placeholder="All departments"
          clearable
          searchable
          w={200}
          data={(units.data?.orgUnits ?? []).map((u) => ({ value: u.id, label: u.name_en }))}
          value={f.orgUnitId || null}
          onChange={(v) => setFilters({ orgUnitId: v ?? '' })}
        />
      </Group>
      <DataTable
        rows={q.data?.events ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        emptyTitle={f.state === 'pending' ? 'Every event letter is processed' : 'No events'}
        emptyHint="Events appear here once applied, for every event that has a letter template (Templates, Letter for an event)."
        selectable={f.state !== 'processed'}
        selected={selected}
        onSelect={setSelected}
        bulkBar={
          <Button size="xs" leftSection={<IconCheck size={14} />} onClick={() => setMarking(true)}>
            Mark as processed
          </Button>
        }
        columns={[
          {
            key: 'employee',
            header: 'Employee',
            render: (r) => (
              <div>
                <Text size="sm" fw={500}>
                  {r.name}
                </Text>
                <Text size="xs" c="dimmed">
                  {r.code}
                </Text>
              </div>
            ),
          },
          { key: 'event', header: 'Event', render: (r) => <Text size="sm">{r.event}</Text> },
          { key: 'date', header: 'Effective date', render: (r) => <Text size="sm">{fmtDate(r.effectiveDate)}</Text> },
          { key: 'changes', header: 'Before and after', render: (r) => <Changes changes={r.changes} /> },
          { key: 'template', header: 'Letter', render: (r) => <Text size="sm">{r.template?.name ?? '—'}</Text> },
          {
            key: 'state',
            header: 'Status',
            render: (r) => (
              <div>
                <StatusPill tone={r.state === 'processed' ? 'success' : 'warning'}>{r.stateLabel}</StatusPill>
                {r.processedBy ? (
                  <Text size="xs" c="dimmed">
                    {r.processedBy}
                  </Text>
                ) : null}
              </div>
            ),
          },
          {
            key: 'action',
            header: '',
            render: (r) => (
              <Group gap="xs" justify="flex-end" wrap="nowrap">
                {r.letter ? (
                  <Anchor size="sm" href={docsApi.letterUrl(r.letter.id)} target="_blank" rel="noopener">
                    {r.letter.refNo}
                  </Anchor>
                ) : null}
                {r.template ? (
                  <Button
                    size="xs"
                    variant={r.state === 'processed' ? 'default' : 'filled'}
                    leftSection={<IconFilePlus size={14} />}
                    onClick={() => setIssuing(r)}
                  >
                    Generate
                  </Button>
                ) : null}
              </Group>
            ),
          },
        ]}
      />
      <IssueLetterDrawer
        opened={!!issuing}
        onClose={() => setIssuing(null)}
        employeeId={issuing?.employeeId}
        templateId={issuing?.template?.id ?? null}
        eventId={issuing?.id ?? null}
        title={issuing ? `${issuing.event} letter for ${issuing.name}` : undefined}
        onIssued={() => {
          void q.reload();
        }}
      />
      <ConfirmDialog
        opened={marking}
        onClose={() => setMarking(false)}
        title="Mark as processed"
        message={`Mark ${selected.size === 1 ? 'this event' : `these ${selected.size} events`} as processed without generating a letter?`}
        confirmLabel="Mark as processed"
        color="brand"
        onConfirm={markProcessed}
      />
    </Stack>
  );
}
