import { Anchor, Button, Group, SegmentedControl, Select, SimpleGrid, Stack, Table, Text, useMatches } from '@mantine/core';
import { useLocalStorage } from '@mantine/hooks';
import { IconFilterOff, IconPaperclip, IconPlus, IconUsersGroup } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { people } from '../../api/people';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { Field } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { Drawer } from '../../components/Panel';
import { MassEventEditor } from '../../components/people/MassEventEditor';
import { CareerRecorder } from '../../components/profile/CareerRecorder';
import { StatusPill } from '../../components/StatusBadge';
import { EVENT_STATES, eventListParams, eventsFiltered, eventState, eventStateOf, lineValue, stateTabLabel } from '../../lib/careerEvents';
import { dualDate, fmtAd, nptDateOf, plural } from '../../lib/format';
import { batchStatus } from '../../lib/massEvents';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const ICON = { size: 16, stroke: 1.6 };
const PAGE_SIZES = [25, 50, 100];
/* Filters in the URL (audit 03 §4): the state tab, RigoHR's filters (employee, dates, event category, branch,
 * department) and the page. */
const DEFAULTS = { state: 'waiting', employeeId: '', from: '', to: '', category: '', branchId: '', orgUnitId: '', page: 1 };
const NO_FILTERS = { employeeId: '', from: '', to: '', category: '', branchId: '', orgUnitId: '' };

/** Effective date as RigoHR shows it: Bikram Sambat, with the AD date below. */
function Effective({ date }) {
  const d = dualDate(date);
  return (
    <div>
      <Text size="sm" className="num">
        {d.bs}
      </Text>
      <Text size="xs" c="dimmed" className="num">
        {d.ad}
      </Text>
    </div>
  );
}

/** One side of the changes (before or after), a line per changed value. */
function Side({ changes, side }) {
  const lines = (changes ?? []).filter((c) => c[side] !== null && c[side] !== undefined && c[side] !== '');
  if (!lines.length)
    return (
      <Text size="xs" c="dimmed">
        —
      </Text>
    );
  return (
    <Stack gap={2}>
      {lines.map((c) => (
        <Text key={c.label} size="xs">
          <Text span c="dimmed" size="xs">
            {c.label}:
          </Text>{' '}
          {lineValue(c[side], fmtAd)}
        </Text>
      ))}
    </Stack>
  );
}

/** RigoHR's View details: the request, who asked and when, the before and after table, and the document. */
function EventDrawer({ row, onClose }) {
  return (
    <Drawer opened={!!row} onClose={onClose} position="right" size="md" title={row ? `${row.name} - ${row.event}` : 'Event'}>
      {row ? (
        <Stack gap="md">
          <Group gap="xs">
            <StatusPill tone={eventState(row.state).tone}>{eventState(row.state).label}</StatusPill>
          </Group>
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <Field label="Employee">
              <Anchor component={Link} to={`/employees/${row.employeeId}`} size="sm">
                {row.name}
              </Anchor>
              {row.code ? ` (${row.code})` : ''}
            </Field>
            <Field label="Event category">{row.categoryLabel ?? '—'}</Field>
            <Field label="Event">{row.event}</Field>
            <Field label="Event reason">{row.reason ?? '—'}</Field>
            <Field label="Effective date">
              {dualDate(row.effectiveDate).bs} ({dualDate(row.effectiveDate).ad})
            </Field>
            <Field label="Requested by">
              {row.requestedBy ?? '—'}
              {row.requestedOn ? `, ${fmtAd(nptDateOf(row.requestedOn))}` : ''}
            </Field>
            {row.decisionReason ? <Field label="Why it was declined">{row.decisionReason}</Field> : null}
            {row.batchId ? <Field label="Recorded through">A mass event</Field> : null}
          </SimpleGrid>
          {row.note ? <Field label="Note">{row.note}</Field> : null}
          {row.changes?.length ? (
            <Table withTableBorder fz="sm" aria-label="Before and after">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>What</Table.Th>
                  <Table.Th>Before</Table.Th>
                  <Table.Th>After</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {row.changes.map((c) => (
                  <Table.Tr key={c.label}>
                    <Table.Td>{c.label}</Table.Td>
                    <Table.Td>{lineValue(c.from, fmtAd)}</Table.Td>
                    <Table.Td>{lineValue(c.to, fmtAd)}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          ) : null}
          {row.file ? (
            <Group gap="xs">
              <IconPaperclip {...ICON} />
              <Anchor href={people.eventFileUrl(row.id)} target="_blank" rel="noopener" size="sm">
                {row.file.filename}
              </Anchor>
            </Group>
          ) : null}
        </Stack>
      ) : null}
    </Drawer>
  );
}

/** RigoHR's Drafts: mass events saved and not yet submitted; a row opens the draft. */
function Drafts({ q, onOpen }) {
  return (
    <DataTable
      rows={q.data?.batches ?? []}
      rowKey={(r) => r.id}
      caption="Mass event drafts"
      loading={q.loading}
      error={q.error}
      onRetry={() => void q.reload()}
      onRowClick={(r) => onOpen(r.id)}
      rowLabel={(r) => `Open the ${r.kindLabel.toLowerCase()} draft`}
      columnsId="mass-event-drafts"
      emptyTitle="No drafts"
      emptyHint="A mass event saved as a draft stays here until it is submitted."
      columns={[
        {
          key: 'event',
          header: 'Event',
          render: (r) => (
            <div>
              <Text size="sm">{r.kindLabel}</Text>
              <Text size="xs" c="dimmed">
                {r.categoryLabel}
              </Text>
            </div>
          ),
        },
        { key: 'reason', header: 'Reason', render: (r) => r.reason ?? '—' },
        { key: 'effective', header: 'Effective', render: (r) => <Effective date={r.effectiveDate} /> },
        { key: 'employees', header: 'Employees', render: (r) => r.employees },
        { key: 'by', header: 'Saved by', render: (r) => r.createdBy ?? '—' },
        { key: 'on', header: 'Last changed', render: (r) => fmtAd(nptDateOf(r.updatedAt)) },
        {
          key: 'status',
          header: 'State',
          render: (r) => <StatusPill tone={batchStatus(r.status).tone}>{batchStatus(r.status).label}</StatusPill>,
        },
      ]}
    />
  );
}

/**
 * Employees › Events (EV-9), as RigoHR's Employee Events: every employee's career events and the changes waiting for a
 * second HR user, by state, with their before and after values; "Record event" opens the career form with an
 * employee picker. "Mass event" (EV-16) records one event for many employees; its drafts are under Drafts.
 */
export default function EventsPage() {
  const [raw, setUrl] = useUrlFilters(DEFAULTS);
  const state = eventStateOf(raw.state);
  const drafts = raw.state === 'drafts';
  const f = { ...raw, state };
  const setF = (patch) => setUrl({ page: 1, ...patch });
  const [pageSize, setPageSize] = useLocalStorage({ key: 'hj-events-page-size', defaultValue: 50 });
  const size = PAGE_SIZES.includes(Number(pageSize)) ? Number(pageSize) : 50;
  const params = eventListParams(f, size);
  const q = useQuery(() => people.events(params), [JSON.stringify(params)]);
  const structure = useQuery(() => people.structure(), []);
  const tabsOrientation = useMatches({ base: 'vertical', sm: 'horizontal' });
  const [open, setOpen] = useState(null);
  const [recording, setRecording] = useState(null);
  const [mass, setMass] = useState(null);
  const batches = useQuery(() => people.careerBatches('draft'), []);
  const rows = q.data?.events ?? [];
  const total = q.data?.total ?? rows.length;
  const filtered = eventsFiltered(f);
  return (
    <Stack gap="md">
      <PageHeader
        title="Employee events"
        subtitle="Promotions, transfers and other career events of every employee, and the ones waiting for a second HR approval."
        actions={
          <Group gap="xs">
            <Button variant="default" leftSection={<IconUsersGroup {...ICON} />} onClick={() => setMass({ id: null })}>
              Mass event
            </Button>
            <Button leftSection={<IconPlus {...ICON} />} onClick={() => setRecording('promotion')}>
              Record event
            </Button>
          </Group>
        }
      />
      <SegmentedControl
        value={drafts ? 'drafts' : state}
        onChange={(v) => setF({ state: v })}
        orientation={tabsOrientation}
        fullWidth={tabsOrientation === 'vertical'}
        style={{ alignSelf: tabsOrientation === 'vertical' ? 'stretch' : 'flex-start' }}
        aria-label="Which events"
        data={[
          ...EVENT_STATES.map((s) => ({ value: s.value, label: stateTabLabel(s.value, q.data?.counts) })),
          { value: 'drafts', label: batches.data ? `Drafts (${batches.data.batches.length})` : 'Drafts' },
        ]}
      />
      {drafts ? <Drafts q={batches} onOpen={(id) => setMass({ id })} /> : null}
      {drafts ? null : (
        <>
          <Group gap="sm" wrap="wrap" align="flex-end">
            <EmployeePicker label="Employee" value={f.employeeId || null} onChange={(v) => setF({ employeeId: v ?? '' })} />
            <DateField
              label="Effective from"
              value={f.from || null}
              onChange={(v) => setF({ from: v ?? '' })}
              w={{ base: 'calc(50% - 6px)', xs: 180 }}
            />
            <DateField label="To" value={f.to || null} onChange={(v) => setF({ to: v ?? '' })} w={{ base: 'calc(50% - 6px)', xs: 180 }} />
            <Select
              label="Event category"
              placeholder="All categories"
              clearable
              value={f.category || null}
              onChange={(v) => setF({ category: v ?? '' })}
              w={{ base: 'calc(50% - 6px)', xs: 200 }}
              data={q.data?.categories ?? []}
            />
            <Select
              label="Branch"
              placeholder="All branches"
              clearable
              searchable
              value={f.branchId || null}
              onChange={(v) => setF({ branchId: v ?? '' })}
              w={{ base: 'calc(50% - 6px)', xs: 180 }}
              data={(structure.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
            />
            <Select
              label="Department"
              placeholder="All departments"
              clearable
              searchable
              value={f.orgUnitId || null}
              onChange={(v) => setF({ orgUnitId: v ?? '' })}
              w={{ base: 'calc(50% - 6px)', xs: 200 }}
              data={(structure.data?.units ?? []).map((u) => ({ value: u.id, label: u.name_en }))}
            />
            {filtered ? (
              <Button
                variant="subtle"
                size="compact-sm"
                mb={6}
                leftSection={<IconFilterOff size={14} stroke={1.6} />}
                onClick={() => setF(NO_FILTERS)}
              >
                Clear filters
              </Button>
            ) : null}
            {q.data ? (
              <Text size="sm" c="dimmed" ml="auto" className="num" aria-live="polite">
                {plural(total, 'event', 'events')}
              </Text>
            ) : null}
          </Group>
          <DataTable
            rows={rows}
            rowKey={(r) => r.id}
            caption="Employee events"
            loading={q.loading}
            error={q.error}
            onRetry={() => void q.reload()}
            onRowClick={(r) => setOpen(r)}
            rowLabel={(r) => `Open ${r.event} of ${r.name}`}
            pagination={{
              page: q.data?.page ?? params.page,
              pageSize: size,
              total,
              onChange: ({ page, pageSize: n }) => {
                if (n !== size) {
                  setPageSize(n);
                  setUrl({ page: 1 });
                } else setUrl({ page });
              },
            }}
            pageSizes={PAGE_SIZES}
            columnsId="employee-events"
            exportCsv={{
              filename: `employee-events-${state}`,
              onExport: () => people.eventsCsv(params, `employee-events-${state}.csv`),
            }}
            emptyTitle={filtered ? 'No events match these filters' : `No ${eventState(state).label.toLowerCase()} events`}
            emptyHint={
              filtered
                ? 'Try other dates or clear the filters.'
                : state === 'waiting'
                  ? 'Career changes waiting for a second HR approval appear here.'
                  : 'Record a promotion, transfer or other event with Record event.'
            }
            {...(filtered ? { emptyAction: { label: 'Clear filters', onClick: () => setF(NO_FILTERS) } } : {})}
            columns={[
              {
                key: 'name',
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
              {
                key: 'event',
                header: 'Event',
                render: (r) => (
                  <div>
                    <Group gap={6} wrap="nowrap">
                      <Text size="sm">{r.event}</Text>
                      {r.file ? <IconPaperclip size={14} stroke={1.6} aria-label="Has a document" /> : null}
                    </Group>
                    {r.categoryLabel ? (
                      <Text size="xs" c="dimmed">
                        {r.categoryLabel}
                      </Text>
                    ) : null}
                  </div>
                ),
              },
              { key: 'reason', header: 'Reason', render: (r) => r.reason ?? '—' },
              { key: 'effective', header: 'Effective', render: (r) => <Effective date={r.effectiveDate} /> },
              { key: 'before', header: 'Before', render: (r) => <Side changes={r.changes} side="from" /> },
              { key: 'after', header: 'After', render: (r) => <Side changes={r.changes} side="to" /> },
              {
                key: 'state',
                header: 'State',
                render: (r) => <StatusPill tone={eventState(r.state).tone}>{eventState(r.state).label}</StatusPill>,
              },
            ]}
          />
        </>
      )}
      <EventDrawer row={open} onClose={() => setOpen(null)} />
      <MassEventEditor
        opened={!!mass}
        batchId={mass?.id ?? null}
        makerChecker={batches.data?.makerChecker}
        onClose={() => setMass(null)}
        onSaved={() => {
          setMass(null);
          void batches.reload();
          void q.reload();
        }}
      />
      <CareerRecorder
        kind={recording}
        onClose={() => setRecording(null)}
        onSaved={() => {
          setRecording(null);
          void q.reload();
        }}
      />
    </Stack>
  );
}
