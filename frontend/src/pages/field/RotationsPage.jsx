import {
  Alert,
  Badge,
  Button,
  Drawer,
  Group,
  List,
  MultiSelect,
  NumberInput,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Tabs,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { employees as empApi, shifts as shiftApi } from '../../api';
import { workforce } from '../../api/workforce';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { fmtAd } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const ICON = { size: 16, stroke: 1.6 };
const OFF = '__off';
const todayIso = () => new Date(Date.now() + 345 * 60_000).toISOString().slice(0, 10);

function useShiftCodes() {
  const q = useQuery(() => shiftApi.list(), []);
  const list = q.data?.shifts ?? [];
  return { list, code: Object.fromEntries(list.map((s) => [s.id, s.code])) };
}

function Cycle({ days, code }) {
  return (
    <Group gap={4} wrap="wrap">
      {days.map((d, i) => (
        <Badge key={i} size="sm" variant={d ? 'light' : 'outline'} color={d ? 'brand' : 'gray'} radius="sm">
          {d ? (code[d] ?? '?') : 'Off'}
        </Badge>
      ))}
    </Group>
  );
}

function PatternsTab() {
  const q = useQuery(() => workforce.patterns(), []);
  const shifts = useShiftCodes();
  const [draft, setDraft] = useState(null);
  const [del, setDel] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k, v) => setDraft((d) => d && { ...d, [k]: v });
  const setLength = (n) =>
    setDraft((d) => d && { ...d, days: Array.from({ length: Math.max(1, Math.min(56, n || 1)) }, (_, i) => d.days[i] ?? null) });
  const save = async () => {
    setBusy(true);
    try {
      const { id, ...body } = draft;
      body.description = body.description?.trim() || null;
      if (id) await workforce.updatePattern(id, body);
      else await workforce.createPattern(body);
      toast.ok('Saved. Apply the crews again to bring the roster up to date.');
      setDraft(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const shiftOptions = [{ value: OFF, label: 'Off' }, ...shifts.list.map((s) => ({ value: s.id, label: `${s.code} · ${s.name_en}` }))];
  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="wrap">
        <Text size="sm" c="dimmed" maw={640}>
          A cycle of days, each a shift or off. Crews follow a pattern from their start date; an off day becomes the weekly off on the
          roster.
        </Text>
        <Button
          size="xs"
          leftSection={<IconPlus {...ICON} />}
          onClick={() => setDraft({ code: '', name: '', description: '', days: Array(7).fill(null), active: true })}
        >
          New pattern
        </Button>
      </Group>
      <DataTable
        rows={q.data?.patterns ?? []}
        rowKey={(p) => p.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        onRowClick={(p) =>
          setDraft({ id: p.id, code: p.code, name: p.name, description: p.description ?? '', days: p.days, active: p.active })
        }
        rowLabel={(p) => `Edit ${p.name}`}
        emptyTitle="No patterns yet"
        emptyHint="For four crews on 8-hour shifts, an 8-day cycle of 2 mornings, 2 afternoons, 2 nights and 2 days off is common."
        columns={[
          {
            key: 'code',
            header: 'Code',
            render: (p) => (
              <Text ff="monospace" size="sm">
                {p.code}
              </Text>
            ),
          },
          { key: 'name', header: 'Name', render: (p) => p.name },
          { key: 'cycle', header: 'Cycle', render: (p) => <Cycle days={p.days} code={shifts.code} /> },
          { key: 'crews', header: 'Crews', align: 'right', render: (p) => p.crews },
          {
            key: 'actions',
            render: (p) => (
              <Button size="compact-xs" variant="subtle" color="red" onClick={() => setDel(p)}>
                Delete
              </Button>
            ),
          },
        ]}
      />
      <Drawer opened={!!draft} onClose={() => setDraft(null)} position="right" size="lg" title={draft?.id ? 'Edit pattern' : 'New pattern'}>
        {draft ? (
          <Stack gap="md">
            <SimpleGrid cols={2}>
              <TextInput
                label="Code"
                required
                maxLength={20}
                value={draft.code}
                onChange={(e) => set('code', e.currentTarget.value.toUpperCase())}
              />
              <NumberInput label="Days in the cycle" min={1} max={56} value={draft.days.length} onChange={(v) => setLength(Number(v))} />
            </SimpleGrid>
            <TextInput label="Name" required value={draft.name} onChange={(e) => set('name', e.currentTarget.value)} />
            <Textarea
              label="Description"
              autosize
              minRows={2}
              value={draft.description}
              onChange={(e) => set('description', e.currentTarget.value)}
            />
            <SimpleGrid cols={{ base: 2, sm: 4 }} spacing="xs">
              {draft.days.map((d, i) => (
                <Select
                  key={i}
                  label={`Day ${i + 1}`}
                  size="xs"
                  allowDeselect={false}
                  data={shiftOptions}
                  value={d ?? OFF}
                  onChange={(v) =>
                    set(
                      'days',
                      draft.days.map((x, j) => (j === i ? (v === OFF ? null : v) : x)),
                    )
                  }
                />
              ))}
            </SimpleGrid>
            <Switch label="Active" checked={draft.active} onChange={(e) => set('active', e.currentTarget.checked)} />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setDraft(null)}>
                Cancel
              </Button>
              <Button onClick={save} loading={busy}>
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
      <ConfirmDialog
        opened={!!del}
        title="Delete pattern"
        message={del ? `Delete ${del.name}? A pattern crews follow cannot be deleted.` : ''}
        confirmLabel="Delete"
        onClose={() => setDel(null)}
        onConfirm={async () => {
          try {
            await workforce.deletePattern(del.id);
            toast.ok('Deleted.');
            await q.reload();
          } catch (e) {
            toast.err(e, 'Not deleted');
          } finally {
            setDel(null);
          }
        }}
      />
    </Stack>
  );
}

function MembersDrawer({ crew, onClose, onChanged }) {
  const q = useQuery(() => (crew ? workforce.crewMembers(crew.id) : Promise.resolve({ members: [] })), [crew?.id]);
  const people = useQuery(() => empApi.list({ status: 'active' }), []);
  const [add, setAdd] = useState({ ids: [], from: todayIso() });
  const [remove, setRemove] = useState({ ids: [], from: todayIso() });
  const now = (q.data?.members ?? []).filter((m) => !m.validTo || m.validTo > todayIso());
  const run = async (fn, ok) => {
    try {
      await fn();
      toast.ok(ok);
      await q.reload();
      onChanged();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Drawer opened={!!crew} onClose={onClose} position="right" size="lg" title={crew ? `Crew ${crew.code}: members` : ''}>
      {crew ? (
        <Stack gap="md">
          <DataTable
            rows={q.data?.members ?? []}
            rowKey={(m) => `${m.employeeId}|${m.validFrom}`}
            loading={q.loading}
            error={q.error}
            onRetry={q.reload}
            emptyTitle="Nobody in this crew yet"
            columns={[
              { key: 'who', header: 'Person', render: (m) => `${m.empCode} · ${m.name}` },
              { key: 'from', header: 'From', render: (m) => fmtAd(m.validFrom) },
              { key: 'to', header: 'Until', render: (m) => (m.validTo ? fmtAd(m.validTo) : 'present') },
            ]}
          />
          <Text fw={600}>Add people</Text>
          <Text size="xs" c="dimmed">
            Someone in another crew leaves it the day before.
          </Text>
          <MultiSelect
            label="People"
            searchable
            data={(people.data?.employees ?? []).map((e) => ({ value: e.id, label: `${e.emp_code} · ${e.name_en}` }))}
            value={add.ids}
            onChange={(ids) => setAdd((a) => ({ ...a, ids }))}
          />
          <Group align="flex-end">
            <DateField label="From" value={add.from} onChange={(v) => setAdd((a) => ({ ...a, from: v }))} />
            <Button
              disabled={!add.ids.length || !add.from}
              onClick={() =>
                run(() => workforce.addCrewMembers(crew.id, add.ids, add.from), 'Added.').then(() => setAdd((a) => ({ ...a, ids: [] })))
              }
            >
              Add
            </Button>
          </Group>
          <Text fw={600}>Take people out</Text>
          <MultiSelect
            label="Members"
            data={now.map((m) => ({ value: m.employeeId, label: `${m.empCode} · ${m.name}` }))}
            value={remove.ids}
            onChange={(ids) => setRemove((r) => ({ ...r, ids }))}
          />
          <Group align="flex-end">
            <DateField label="From" value={remove.from} onChange={(v) => setRemove((r) => ({ ...r, from: v }))} />
            <Button
              color="red"
              variant="light"
              disabled={!remove.ids.length || !remove.from}
              onClick={() =>
                run(() => workforce.removeCrewMembers(crew.id, remove.ids, remove.from), 'Taken out.').then(() =>
                  setRemove((r) => ({ ...r, ids: [] })),
                )
              }
            >
              Take out
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Drawer>
  );
}

function CrewsTab() {
  const q = useQuery(() => workforce.crews(), []);
  const patterns = useQuery(() => workforce.patterns(), []);
  const [draft, setDraft] = useState(null);
  const [members, setMembers] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k, v) => setDraft((d) => d && { ...d, [k]: v });
  const save = async () => {
    setBusy(true);
    try {
      const { id, ...body } = draft;
      if (id) await workforce.updateCrew(id, body);
      else await workforce.createCrew(body);
      toast.ok('Saved.');
      setDraft(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="wrap">
        <Text size="sm" c="dimmed" maw={640}>
          On its start date a crew is on day 1 of its pattern. Crews of a 3- or 4-crew operation share a pattern with start dates a few days
          apart.
        </Text>
        <Button
          size="xs"
          leftSection={<IconPlus {...ICON} />}
          onClick={() => setDraft({ code: '', name: '', patternId: null, anchorDate: todayIso(), active: true })}
        >
          New crew
        </Button>
      </Group>
      <DataTable
        rows={q.data?.crews ?? []}
        rowKey={(c) => c.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        onRowClick={(c) =>
          setDraft({ id: c.id, code: c.code, name: c.name, patternId: c.pattern_id, anchorDate: c.anchor_date, active: c.active })
        }
        rowLabel={(c) => `Edit crew ${c.code}`}
        emptyTitle="No crews yet"
        columns={[
          {
            key: 'code',
            header: 'Code',
            render: (c) => (
              <Text ff="monospace" size="sm">
                {c.code}
              </Text>
            ),
          },
          { key: 'name', header: 'Name', render: (c) => c.name },
          { key: 'pattern', header: 'Pattern', render: (c) => c.pattern_code },
          { key: 'anchor', header: 'Day 1 on', render: (c) => fmtAd(c.anchor_date) },
          { key: 'members', header: 'Members now', align: 'right', render: (c) => c.members_now },
          {
            key: 'active',
            header: 'Status',
            render: (c) => <StatusPill tone={c.active ? 'success' : 'neutral'}>{c.active ? 'Active' : 'Inactive'}</StatusPill>,
          },
          {
            key: 'actions',
            render: (c) => (
              <Button size="compact-xs" variant="light" onClick={() => setMembers(c)}>
                Members
              </Button>
            ),
          },
        ]}
      />
      <Drawer opened={!!draft} onClose={() => setDraft(null)} position="right" size="md" title={draft?.id ? 'Edit crew' : 'New crew'}>
        {draft ? (
          <Stack gap="md">
            <TextInput
              label="Code"
              required
              maxLength={20}
              value={draft.code}
              onChange={(e) => set('code', e.currentTarget.value.toUpperCase())}
            />
            <TextInput label="Name" required value={draft.name} onChange={(e) => set('name', e.currentTarget.value)} />
            <Select
              label="Pattern"
              required
              data={(patterns.data?.patterns ?? []).map((p) => ({ value: p.id, label: `${p.code} · ${p.name}` }))}
              value={draft.patternId}
              onChange={(v) => set('patternId', v)}
            />
            <DateField
              label="Day 1 of the pattern on"
              description="Shift this by a few days for each crew so the crews cover each other."
              value={draft.anchorDate}
              onChange={(v) => set('anchorDate', v)}
            />
            <Switch label="Active" checked={draft.active} onChange={(e) => set('active', e.currentTarget.checked)} />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setDraft(null)}>
                Cancel
              </Button>
              <Button onClick={save} loading={busy}>
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
      <MembersDrawer crew={members} onClose={() => setMembers(null)} onChanged={q.reload} />
    </Stack>
  );
}

function ApplyTab() {
  const crews = useQuery(() => workforce.crews(), []);
  const [f, setF] = useState({ from: todayIso(), to: null, crewIds: [], overwriteManual: false });
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async (dryRun) => {
    setBusy(true);
    try {
      const r = await workforce.applyRotation({ ...f, crewIds: f.crewIds.length ? f.crewIds : undefined, dryRun });
      setResult(r);
      if (!dryRun) toast.ok(`Roster updated: ${r.written} cells written, ${r.removed} removed.`);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const sk = result?.skipped ?? {};
  return (
    <Stack gap="md">
      <Text size="sm" c="dimmed" maw={680}>
        Writes the crews&apos; patterns into the roster. Cells you set by hand stay unless you choose to replace them; days payroll has
        locked and your own row are never changed. Preview first: nothing is written until you apply.
      </Text>
      <Group align="flex-end" wrap="wrap">
        <DateField label="From" required value={f.from} onChange={(v) => setF((x) => ({ ...x, from: v }))} />
        <DateField label="To" required value={f.to} onChange={(v) => setF((x) => ({ ...x, to: v }))} />
        <MultiSelect
          label="Crews"
          placeholder="All active crews"
          miw={240}
          data={(crews.data?.crews ?? []).filter((c) => c.active).map((c) => ({ value: c.id, label: `${c.code} · ${c.name}` }))}
          value={f.crewIds}
          onChange={(v) => setF((x) => ({ ...x, crewIds: v }))}
        />
      </Group>
      <Switch
        label="Replace cells set by hand"
        checked={f.overwriteManual}
        onChange={(e) => setF((x) => ({ ...x, overwriteManual: e.currentTarget.checked }))}
      />
      <Group>
        <Button variant="default" onClick={() => run(true)} loading={busy} disabled={!f.from || !f.to}>
          Preview
        </Button>
        <Button onClick={() => run(false)} loading={busy} disabled={!result?.dryRun || !f.from || !f.to}>
          Apply to the roster
        </Button>
      </Group>
      {result ? (
        <Stack gap="md">
          <StatStrip
            label="Rotation result"
            stats={[
              { key: 'w', label: result.dryRun ? 'Cells to write' : 'Cells written', value: result.written },
              { key: 'u', label: 'Already right', value: result.unchanged },
              { key: 'r', label: result.dryRun ? 'Stale cells to remove' : 'Stale cells removed', value: result.removed },
              { key: 'm', label: 'Kept (set by hand)', value: sk.manual ?? 0 },
              { key: 'l', label: 'Locked by payroll', value: sk.locked ?? 0 },
              { key: 'o', label: 'Not yours to roster', value: (sk.own ?? 0) + (sk.notAllowed ?? 0) },
            ]}
          />
          {result.warnings?.length ? (
            <Alert color="yellow" variant="light" title={`Working-time warnings (${result.warnings.length})`}>
              <List size="sm" spacing={2}>
                {result.warnings.slice(0, 50).map((w, i) => (
                  <List.Item key={i}>{w.message}</List.Item>
                ))}
              </List>
              {result.warnings.length > 50 ? (
                <Text size="xs">and {result.warnings.length - 50} more (see the working-time report).</Text>
              ) : null}
            </Alert>
          ) : null}
          <DataTable
            rows={result.cells ?? []}
            rowKey={(c) => `${c.employeeId}|${c.date}`}
            emptyTitle="Nothing to write"
            columns={[
              { key: 'who', header: 'Person', render: (c) => `${c.empCode} · ${c.name}` },
              { key: 'date', header: 'Date', render: (c) => fmtAd(c.date) },
              { key: 'shift', header: 'Shift', render: (c) => c.shiftCode ?? 'Off' },
            ]}
          />
        </Stack>
      ) : null}
    </Stack>
  );
}

const TABS = [
  { value: 'patterns', label: 'Patterns', element: <PatternsTab /> },
  { value: 'crews', label: 'Crews', element: <CrewsTab /> },
  { value: 'apply', label: 'Apply to the roster', element: <ApplyTab /> },
];

/** Attendance administrators: rotation patterns, crews, and writing them into the roster (docs/industrial-baseline.md §3). */
export default function RotationsPage() {
  const [f, setFilters] = useUrlFilters({ tab: TABS[0].value });
  const tab = TABS.some((t) => t.value === f.tab) ? f.tab : TABS[0].value;
  return (
    <Stack gap="lg">
      <PageHeader title="Rotations" subtitle="Shift patterns and crews for continuous operations, applied to the roster by date range." />
      <Tabs value={tab} onChange={(v) => setFilters({ tab: v })} keepMounted={false}>
        <Tabs.List>
          {TABS.map((t) => (
            <Tabs.Tab key={t.value} value={t.value}>
              {t.label}
            </Tabs.Tab>
          ))}
        </Tabs.List>
        {TABS.map((t) => (
          <Tabs.Panel key={t.value} value={t.value} pt="md">
            {t.element}
          </Tabs.Panel>
        ))}
      </Tabs>
    </Stack>
  );
}
