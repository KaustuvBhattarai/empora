import {
  ActionIcon,
  Badge,
  Button,
  Group,
  MultiSelect,
  NumberInput,
  Paper,
  Progress,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconArrowLeft, IconPlus, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { useAuth } from '../../auth/AuthProvider';
import { performance as perfApi } from '../../api/performance';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { ExpandableText } from '../../components/ExpandableText';
import { StatStrip } from '../../components/Kpi';
import { SectionTitle } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { fmtDateShort, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { ICON, PHASE_LABEL, PhaseBadge, ratingLabel } from './parts';
import { ReviewForm } from './ReviewForm';

const NEXT = {
  self_review: 'Open manager reviews',
  manager_review: 'Next phase',
  peer_review: 'Start calibration',
  calibration: 'Release results',
  released: 'Close cycle',
};

/** Review cycles: HR runs them phase by phase; managers review their team in each. HR also keeps the competency framework. */
export default function ReviewCyclesPage() {
  const { hasRole } = useAuth();
  const hr = hasRole('hr');
  // The open cycle and its participant filter are in the URL, so a link can open "who has not done their self review".
  const [f, setFilters] = useUrlFilters({ view: 'cycles', cycle: '', filter: 'all' });
  const view = hr && f.view === 'competencies' ? 'competencies' : 'cycles';
  if (f.cycle)
    return (
      <CycleDetail
        id={f.cycle}
        hr={hr}
        filter={f.filter}
        setFilter={(v) => setFilters({ filter: v })}
        onBack={() => setFilters({ cycle: '', filter: 'all' })}
      />
    );
  return (
    <Stack gap="lg">
      {hr ? (
        <SegmentedControl
          value={view}
          onChange={(v) => setFilters({ view: v })}
          data={[
            { value: 'cycles', label: 'Review cycles' },
            { value: 'competencies', label: 'Competencies' },
          ]}
          style={{ alignSelf: 'flex-start' }}
        />
      ) : null}
      {view === 'cycles' ? <CycleList hr={hr} onOpen={(id) => setFilters({ cycle: id, filter: 'all' })} /> : <Competencies />}
    </Stack>
  );
}

function CycleList({ hr, onOpen }) {
  const q = useQuery(() => perfApi.cycles(), []);
  const [edit, setEdit] = useState(null);
  return (
    <Stack gap="md">
      <SectionTitle
        hint={
          hr
            ? 'Each cycle moves through self review, manager review, optional peer review, calibration and release.'
            : 'Cycles where you review your team.'
        }
        actions={
          hr ? (
            <Button size="xs" leftSection={<IconPlus {...ICON} />} onClick={() => setEdit('new')}>
              New cycle
            </Button>
          ) : undefined
        }
      >
        Review cycles
      </SectionTitle>
      <DataTable
        rows={q.data?.cycles ?? []}
        rowKey={(c) => c.id}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        onRowClick={(c) => onOpen(c.id)}
        rowLabel={(c) => `Open the review cycle ${c.name}`}
        emptyTitle="No review cycles yet"
        emptyHint={hr ? 'Create an annual or half-yearly cycle, then launch it.' : 'HR has not started a cycle for your team.'}
        columns={[
          {
            key: 'name',
            header: 'Cycle',
            render: (c) => (
              <div>
                <Text size="sm" fw={500}>
                  {c.name}
                </Text>
                <Text size="xs" c="dimmed">
                  {fmtDateShort(c.period_start)} to {fmtDateShort(c.period_end)}
                </Text>
              </div>
            ),
          },
          { key: 'phase', header: 'Phase', render: (c) => <PhaseBadge phase={c.status} /> },
          {
            key: 'progress',
            header: 'Self / manager done',
            render: (c) => (
              <Text size="sm">{c.participants ? `${c.self_done ?? 0} / ${c.manager_done ?? 0} of ${c.participants}` : '—'}</Text>
            ),
          },
          {
            key: 'weights',
            header: 'Goals / competencies',
            render: (c) => (
              <Text size="sm">
                {Number(c.goals_weight)}% / {Number(c.competency_weight)}%
              </Text>
            ),
          },
          ...(hr
            ? [
                {
                  key: 'edit',
                  header: '',
                  render: (c) =>
                    c.status !== 'closed' ? (
                      <Button
                        size="compact-xs"
                        variant="subtle"
                        onClick={(e) => {
                          e.stopPropagation();
                          setEdit(c);
                        }}
                      >
                        Edit
                      </Button>
                    ) : null,
                },
              ]
            : []),
        ]}
      />
      <CycleDrawer cycle={edit} onClose={() => setEdit(null)} onSaved={() => void q.reload()} />
    </Stack>
  );
}

function CycleDrawer({ cycle, onClose, onSaved }) {
  const existing = cycle && cycle !== 'new' ? cycle : null;
  const draft = !existing || existing.status === 'draft';
  const depts = useQuery(() => perfApi.departments(), [!!cycle], { enabled: !!cycle });
  const [f, setF] = useState({});
  const [key, setKey] = useState(null);
  const k = existing?.id ?? (cycle === 'new' ? 'new' : null);
  if (k !== key) {
    setKey(k);
    setF(
      existing
        ? {
            name: existing.name,
            periodStart: existing.period_start,
            periodEnd: existing.period_end,
            goalsWeight: Number(existing.goals_weight),
            competencyWeight: Number(existing.competency_weight),
            peerEnabled: existing.peer_enabled,
            peerMin: existing.peer_min,
            selfDue: existing.self_due,
            managerDue: existing.manager_due,
            peerDue: existing.peer_due,
            calibrationDue: existing.calibration_due,
            orgUnitIds: existing.filter?.orgUnitIds ?? [],
            joinedBefore: existing.filter?.joinedBefore ?? null,
            ratingLabels: existing.rating_labels,
          }
        : {
            name: '',
            periodStart: null,
            periodEnd: null,
            goalsWeight: 60,
            competencyWeight: 40,
            peerEnabled: false,
            peerMin: 3,
            orgUnitIds: [],
            joinedBefore: null,
            ratingLabels: ['Needs improvement', 'Partly meets', 'Meets expectations', 'Exceeds expectations', 'Outstanding'],
          },
    );
  }
  const set = (n, v) => setF((x) => ({ ...x, [n]: v }));
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const deadlines = {
        name: f.name,
        selfDue: f.selfDue ?? null,
        managerDue: f.managerDue ?? null,
        peerDue: f.peerDue ?? null,
        calibrationDue: f.calibrationDue ?? null,
        peerMin: f.peerMin,
      };
      const body = draft
        ? {
            ...deadlines,
            periodStart: f.periodStart,
            periodEnd: f.periodEnd,
            goalsWeight: f.goalsWeight,
            competencyWeight: f.competencyWeight,
            peerEnabled: f.peerEnabled,
            ratingLabels: f.ratingLabels,
            filter: {
              ...(f.orgUnitIds.length ? { orgUnitIds: f.orgUnitIds } : {}),
              ...(f.joinedBefore ? { joinedBefore: f.joinedBefore } : {}),
            },
          }
        : deadlines;
      if (existing) await perfApi.updateCycle(existing.id, body);
      else await perfApi.createCycle(body);
      toast.ok('Cycle saved.');
      onSaved();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const del = async () => {
    if (!existing) return;
    try {
      await perfApi.deleteCycle(existing.id);
      toast.ok('Deleted.');
      onSaved();
      onClose();
    } catch (e) {
      toast.err(e);
    }
  };
  const labels = f.ratingLabels ?? [];
  return (
    <Drawer opened={!!cycle} onClose={onClose} position="right" size="lg" title={existing ? 'Edit cycle' : 'New review cycle'}>
      <Stack gap="sm">
        <TextInput
          label="Name"
          required
          placeholder="Annual review 2083/84"
          value={String(f.name ?? '')}
          onChange={(e) => set('name', e.currentTarget.value)}
        />
        <SimpleGrid cols={2}>
          <DateField label="Period from" required disabled={!draft} value={f.periodStart ?? null} onChange={(v) => set('periodStart', v)} />
          <DateField label="Period to" required disabled={!draft} value={f.periodEnd ?? null} onChange={(v) => set('periodEnd', v)} />
          <NumberInput
            label="Goals weight (%)"
            disabled={!draft}
            min={0}
            max={100}
            value={Number(f.goalsWeight)}
            onChange={(v) => {
              set('goalsWeight', Number(v) || 0);
              set('competencyWeight', 100 - (Number(v) || 0));
            }}
          />
          <NumberInput label="Competencies weight (%)" disabled value={Number(f.competencyWeight)} />
        </SimpleGrid>
        <Switch
          label="Include peer (360) feedback"
          disabled={!draft}
          checked={!!f.peerEnabled}
          onChange={(e) => set('peerEnabled', e.currentTarget.checked)}
        />
        {f.peerEnabled ? (
          <NumberInput
            label="Minimum responses before an employee sees peer feedback"
            min={1}
            max={10}
            value={Number(f.peerMin)}
            onChange={(v) => set('peerMin', Number(v) || 3)}
          />
        ) : null}
        <Text fw={600} size="sm" mt="xs">
          Deadlines
        </Text>
        <SimpleGrid cols={2}>
          <DateField label="Self review" value={f.selfDue ?? null} onChange={(v) => set('selfDue', v)} />
          <DateField label="Manager review" value={f.managerDue ?? null} onChange={(v) => set('managerDue', v)} />
          {f.peerEnabled ? <DateField label="Peer review" value={f.peerDue ?? null} onChange={(v) => set('peerDue', v)} /> : null}
          <DateField label="Calibration" value={f.calibrationDue ?? null} onChange={(v) => set('calibrationDue', v)} />
        </SimpleGrid>
        {draft ? (
          <>
            <Text fw={600} size="sm" mt="xs">
              Who takes part
            </Text>
            <MultiSelect
              label="Departments"
              placeholder="All departments"
              value={f.orgUnitIds ?? []}
              onChange={(v) => set('orgUnitIds', v)}
              data={(depts.data?.departments ?? []).map((d) => ({ value: d.id, label: d.name_en }))}
            />
            <DateField
              label="Joined on or before"
              description="Leave empty to include everyone active"
              value={f.joinedBefore ?? null}
              onChange={(v) => set('joinedBefore', v)}
              maxDate={todayNpt()}
            />
            <Text fw={600} size="sm" mt="xs">
              Rating scale
            </Text>
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              {labels.map((l, i) => (
                <TextInput
                  key={i}
                  label={`${i + 1}`}
                  value={l}
                  onChange={(e) => {
                    const v = e.currentTarget.value;
                    set(
                      'ratingLabels',
                      labels.map((x, j) => (j === i ? v : x)),
                    );
                  }}
                />
              ))}
            </SimpleGrid>
          </>
        ) : (
          <Text size="xs" c="dimmed">
            After launch only the name, deadlines and the peer minimum can change.
          </Text>
        )}
        <Group justify="space-between" mt="sm">
          {existing?.status === 'draft' ? (
            <Button variant="subtle" color="red" onClick={del}>
              Delete
            </Button>
          ) : (
            <span />
          )}
          <Button onClick={save} loading={busy} disabled={!String(f.name ?? '').trim() || !f.periodStart || !f.periodEnd}>
            Save
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

/** The participants behind each headline number (`filter` in the URL). */
const PARTICIPANTS = {
  all: () => true,
  self: (r) => !r.self_submitted_at,
  manager: (r) => !r.manager_submitted_at,
  acknowledged: (r) => !!r.acknowledged_at,
};

function CycleDetail({ id, hr, filter: rawFilter, setFilter, onBack }) {
  const q = useQuery(() => perfApi.cycle(id), [id]);
  const cal = useQuery(() => perfApi.calibration(id), [id], { enabled: hr && q.data?.cycle.status === 'calibration' });
  const [open, setOpen] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const filter = PARTICIPANTS[rawFilter] ? rawFilter : 'all';
  const c = q.data?.cycle;
  const rows = q.data?.reviews ?? [];
  const shown = rows.filter(PARTICIPANTS[filter]);
  const toggle = (value) => setFilter(filter === value ? 'all' : value);
  const run = async () => {
    if (!c || !confirm) return;
    try {
      if (confirm === 'launch') {
        const r = await perfApi.launchCycle(c.id);
        toast.ok(`Launched for ${r.participants} people.`);
      } else {
        const r = await perfApi.advanceCycle(c.id);
        toast.ok(`Moved to ${PHASE_LABEL[r.status]}.`);
      }
      setConfirm(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
      setConfirm(null);
    }
  };
  const selfDone = rows.filter((r) => r.self_submitted_at).length;
  const mgrDone = rows.filter((r) => r.manager_submitted_at).length;
  const acknowledged = rows.filter(PARTICIPANTS.acknowledged).length;
  return (
    <Stack gap="lg">
      <Group justify="space-between" wrap="wrap">
        <Group gap="xs">
          <ActionIcon variant="subtle" onClick={onBack} aria-label="Back to cycles">
            <IconArrowLeft {...ICON} />
          </ActionIcon>
          <div>
            <Group gap="xs">
              <Text fw={600} size="lg">
                {c?.name ?? ''}
              </Text>
              {c ? <PhaseBadge phase={c.status} /> : null}
            </Group>
            {c ? (
              <Text size="xs" c="dimmed">
                {fmtDateShort(c.period_start)} to {fmtDateShort(c.period_end)}
              </Text>
            ) : null}
          </div>
        </Group>
        {hr && c ? (
          c.status === 'draft' ? (
            <Button onClick={() => setConfirm('launch')}>Launch cycle</Button>
          ) : NEXT[c.status] ? (
            <Button onClick={() => setConfirm('advance')}>
              {c.status === 'manager_review' && !c.peer_enabled
                ? 'Start calibration'
                : c.status === 'manager_review'
                  ? 'Open peer review'
                  : NEXT[c.status]}
            </Button>
          ) : null
        ) : null}
      </Group>
      {c && c.status !== 'draft' ? (
        <StatStrip
          label="Progress of this cycle"
          stats={[
            {
              key: 'n',
              label: 'People',
              value: rows.length,
              help: 'Everyone with a review in this cycle.',
              onClick: () => setFilter('all'),
              active: filter === 'all',
            },
            {
              key: 's',
              label: 'Self reviews pending',
              value: rows.length - selfDone,
              hint: `${selfDone} of ${rows.length} done`,
              help: 'People who have not submitted their self review yet.',
              onClick: () => toggle('self'),
              active: filter === 'self',
            },
            {
              key: 'm',
              label: 'Manager reviews pending',
              value: rows.length - mgrDone,
              hint: `${mgrDone} of ${rows.length} done`,
              help: 'Reviews the manager (or HR, for people without a manager) has not submitted yet.',
              onClick: () => toggle('manager'),
              active: filter === 'manager',
              ...(mgrDone < rows.length && ['calibration', 'released'].includes(c.status) ? { tone: 'warn' } : {}),
            },
            {
              key: 'a',
              label: 'Acknowledged',
              value: acknowledged,
              help: 'People who have read and acknowledged their released review.',
              onClick: () => toggle('acknowledged'),
              active: filter === 'acknowledged',
            },
          ]}
        />
      ) : null}
      {c?.status === 'draft' ? (
        <Text size="sm" c="dimmed">
          Launching creates a review for every active employee in scope, with their goals for the period and the competencies of their role,
          and tells them their self review is open.
        </Text>
      ) : null}
      {hr && cal.data ? (
        <Distribution
          overall={cal.data.distribution.overall}
          byDepartment={cal.data.distribution.byDepartment}
          labels={c?.rating_labels ?? []}
        />
      ) : null}
      {c && c.status !== 'draft' ? (
        <>
          <SegmentedControl
            size="xs"
            value={filter}
            onChange={(v) => setFilter(v)}
            style={{ alignSelf: 'flex-start', maxWidth: '100%' }}
            aria-label="Show participants"
            data={[
              { value: 'all', label: 'Everyone' },
              { value: 'self', label: 'Self review pending' },
              { value: 'manager', label: 'Manager review pending' },
              { value: 'acknowledged', label: 'Acknowledged' },
            ]}
          />
          <DataTable
            rows={shown}
            rowKey={(r) => r.id}
            loading={q.loading}
            error={q.error}
            onRetry={() => void q.reload()}
            onRowClick={(r) => setOpen(r.id)}
            rowLabel={(r) => `Open the review of ${r.name_en}`}
            emptyTitle={filter === 'all' ? 'Nobody in this cycle' : 'Nobody here'}
            emptyHint={filter === 'all' ? undefined : 'Everyone is past this step.'}
            {...(filter === 'all' ? {} : { emptyAction: { label: 'Show everyone', onClick: () => setFilter('all'), variant: 'default' } })}
            columns={[
              {
                key: 'name',
                header: 'Employee',
                render: (r) => (
                  <div>
                    <Text size="sm" fw={500}>
                      {r.name_en}
                    </Text>
                    <Text size="xs" c="dimmed">
                      {[r.designation, r.department].filter(Boolean).join(' · ')}
                    </Text>
                  </div>
                ),
              },
              {
                key: 'mgr',
                header: 'Manager',
                render: (r) => (
                  <Text size="sm">
                    {r.manager_name ?? (
                      <Text span c="var(--hj-warning-text)" size="sm">
                        None (HR reviews)
                      </Text>
                    )}
                  </Text>
                ),
              },
              {
                key: 'self',
                header: 'Self review',
                render: (r) => (
                  <StatusPill tone={r.self_submitted_at ? 'success' : 'neutral'}>{r.self_submitted_at ? 'Done' : 'Pending'}</StatusPill>
                ),
              },
              {
                key: 'm',
                header: 'Manager review',
                render: (r) => (
                  <StatusPill tone={r.manager_submitted_at ? 'success' : 'neutral'}>
                    {r.manager_submitted_at ? 'Done' : 'Pending'}
                  </StatusPill>
                ),
              },
              ...(c.peer_enabled
                ? [
                    {
                      key: 'p',
                      header: 'Peers',
                      render: (r) => (
                        <Text size="sm">
                          {r.peers_done}/{r.peers_total}
                          {r.peers_pending ? (
                            <Text span c="var(--hj-warning-text)" size="xs">
                              {' '}
                              · {r.peers_pending} to approve
                            </Text>
                          ) : null}
                        </Text>
                      ),
                    },
                  ]
                : []),
              {
                key: 'score',
                header: 'Rating',
                render: (r) => (
                  <Text size="sm">
                    {r.final_rating
                      ? ratingLabel(r.final_rating, c.rating_labels)
                      : r.manager_score
                        ? ratingLabel(r.manager_score, c.rating_labels)
                        : '—'}
                  </Text>
                ),
              },
            ]}
          />
        </>
      ) : null}
      <ReviewForm
        reviewId={open}
        onClose={() => setOpen(null)}
        onChanged={() => {
          void q.reload();
          if (cal.data) void cal.reload();
        }}
      />
      <ConfirmDialog
        opened={!!confirm}
        color="brand"
        title={confirm === 'launch' ? 'Launch this cycle?' : `Move to ${c ? PHASE_LABEL[nextPhase(c)] : ''}?`}
        confirmLabel={confirm === 'launch' ? 'Launch' : 'Continue'}
        message={
          confirm === 'launch'
            ? 'Everyone in scope is notified and the setup is locked.'
            : c?.status === 'calibration'
              ? 'Employees will see their final ratings and manager comments. Training needs become enrolments.'
              : 'Everyone involved in the next phase is notified.'
        }
        onConfirm={run}
        onClose={() => setConfirm(null)}
      />
    </Stack>
  );
}

function nextPhase(c) {
  const order = ['draft', 'self_review', 'manager_review', 'peer_review', 'calibration', 'released', 'closed'];
  let i = order.indexOf(c.status) + 1;
  if (order[i] === 'peer_review' && !c.peer_enabled) i++;
  return order[Math.min(i, order.length - 1)];
}

/** Rating distribution overall and by department, for calibration. */
function Distribution({ overall, byDepartment, labels }) {
  const total = overall.reduce((a, b) => a + b, 0) || 1;
  const COLORS = ['red', 'orange', 'gray', 'teal', 'green'];
  return (
    <Paper withBorder radius="lg" p="md">
      <Stack gap="sm">
        <Text fw={600}>Rating distribution</Text>
        <Progress.Root size={22} radius="md">
          {overall.map((n, i) =>
            n ? (
              <Progress.Section key={i} value={(n / total) * 100} color={COLORS[i]}>
                <Progress.Label>
                  {i + 1}: {n}
                </Progress.Label>
              </Progress.Section>
            ) : null,
          )}
        </Progress.Root>
        <Group gap="md" wrap="wrap">
          {labels.map((l, i) => (
            <Text key={i} size="xs" c="dimmed">
              {i + 1} = {l}
            </Text>
          ))}
        </Group>
        <DataTable
          rows={Object.entries(byDepartment).map(([department, counts]) => {
            const cnt = counts.reduce((a, b) => a + b, 0);
            return { department, counts, avg: cnt ? counts.reduce((sum, n, i) => sum + n * (i + 1), 0) / cnt : 0 };
          })}
          rowKey={(r) => r.department}
          caption="Ratings by department"
          emptyTitle="No final ratings yet"
          columns={[
            { key: 'department', header: 'Department', render: (r) => <Text size="sm">{r.department}</Text> },
            ...[1, 2, 3, 4, 5].map((n) => ({
              key: `r${n}`,
              header: labels[n - 1] ? `${n} · ${labels[n - 1]}` : String(n),
              align: 'right',
              render: (r) => <span className="num">{r.counts[n - 1] || '—'}</span>,
            })),
            { key: 'avg', header: 'Average', align: 'right', render: (r) => <span className="num">{r.avg.toFixed(2)}</span> },
          ]}
        />
        <Text size="xs" c="dimmed">
          Open a review to set its final rating. Every change needs a reason and is recorded.
        </Text>
      </Stack>
    </Paper>
  );
}

const KIND = [
  { value: 'knowledge', label: 'Knowledge' },
  { value: 'skill', label: 'Skill' },
  { value: 'attitude', label: 'Attitude' },
  { value: 'ability', label: 'Ability' },
];
// Rigo's KSA library: knowledge, skill and ability statements (CH-19).
const KSA_KINDS = KIND.filter((k) => k.value !== 'attitude');

function Competencies() {
  const q = useQuery(() => perfApi.competencies({ all: '1' }), []);
  const [edit, setEdit] = useState(null);
  const [bulk, setBulk] = useState(null);
  const [kindFilter, setKindFilter] = useState('all');
  const [busy, setBusy] = useState(false);
  const rows = (q.data?.competencies ?? []).filter((c) => kindFilter === 'all' || c.kind === kindFilter);
  const saveBulk = async () => {
    setBusy(true);
    try {
      const r = await perfApi.bulkCompetencies({
        kind: bulk.kind,
        group: bulk.group?.trim() || null,
        designations: bulk.designations ?? [],
        lines: bulk.lines,
      });
      toast.ok(`${r.added} added${r.skipped ? `, ${r.skipped} already in the library` : ''}.`);
      setBulk(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const save = async () => {
    if (!edit) return;
    setBusy(true);
    try {
      const body = {
        kind: edit.kind ?? 'skill',
        name: edit.name,
        group: edit.group_name?.trim() || null,
        description: edit.description || null,
        indicators: (edit.indicators ?? []).filter((i) => i.text.trim()),
        designations: edit.designations ?? [],
        grades: edit.grades ?? [],
        active: edit.active ?? true,
      };
      if (edit.id) await perfApi.updateCompetency(edit.id, body);
      else await perfApi.createCompetency(body);
      toast.ok('Competency saved.');
      setEdit(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const indicator = (level) => edit?.indicators?.find((i) => i.level === level)?.text ?? '';
  const setIndicator = (level, text) =>
    setEdit(
      (x) =>
        x && {
          ...x,
          indicators: [...(x.indicators ?? []).filter((i) => i.level !== level), { level, text }].sort((a, b) => a.level - b.level),
        },
    );
  return (
    <Stack gap="md">
      <SectionTitle
        hint="Knowledge, skills, abilities and attitudes expected in each role. Each review rates the competencies that apply to the person's designation and grade; the knowledge, skill and ability statements are the KSAs on the record's job description."
        actions={
          <Group gap="xs">
            <Select
              size="xs"
              w={130}
              aria-label="Type"
              value={kindFilter}
              onChange={(v) => setKindFilter(v ?? 'all')}
              data={[{ value: 'all', label: 'All types' }, ...KIND]}
              allowDeselect={false}
            />
            <Button
              size="xs"
              variant="default"
              leftSection={<IconPlus {...ICON} />}
              onClick={() => setBulk({ kind: 'knowledge', group: '', designations: [], lines: '' })}
            >
              Add KSAs in bulk
            </Button>
            <Button
              size="xs"
              leftSection={<IconPlus {...ICON} />}
              onClick={() => setEdit({ kind: 'skill', indicators: [], designations: [], grades: [], active: true })}
            >
              New competency
            </Button>
          </Group>
        }
      >
        Competency framework
      </SectionTitle>
      <DataTable
        rows={rows}
        rowKey={(c) => c.id}
        loading={q.loading}
        error={q.error}
        onRowClick={(c) => setEdit(c)}
        emptyTitle="No competencies yet"
        emptyHint="Start with five or six that matter across the company, such as Communication and Ownership."
        columns={[
          {
            key: 'name',
            header: 'Competency',
            render: (c) => (
              <div>
                <Text size="sm" fw={500}>
                  {c.name}
                </Text>
                {c.description ? (
                  <ExpandableText size="xs" c="dimmed" lines={2}>
                    {c.description}
                  </ExpandableText>
                ) : null}
              </div>
            ),
          },
          {
            key: 'kind',
            header: 'Type',
            render: (c) => (
              <Badge variant="light" color={c.kind === 'knowledge' ? 'blue' : c.kind === 'skill' ? 'grape' : 'teal'}>
                {KIND.find((k) => k.value === c.kind)?.label ?? c.kind}
              </Badge>
            ),
          },
          { key: 'group', header: 'Group', render: (c) => <Text size="sm">{c.group_name ?? '—'}</Text> },
          {
            key: 'applies',
            header: 'Applies to',
            render: (c) => (
              <Text size="sm">
                {[c.designations.length ? c.designations.join(', ') : null, c.grades.length ? `Grades ${c.grades.join(', ')}` : null]
                  .filter(Boolean)
                  .join(' · ') || 'Everyone'}
              </Text>
            ),
          },
          {
            key: 'active',
            header: '',
            render: (c) =>
              c.active ? null : (
                <Badge variant="light" color="gray">
                  Inactive
                </Badge>
              ),
          },
        ]}
      />
      <Drawer opened={!!edit} onClose={() => setEdit(null)} size="lg" title={edit?.id ? 'Edit competency' : 'New competency'}>
        {edit ? (
          <Stack gap="sm">
            <SimpleGrid cols={2}>
              <TextInput
                label="Name"
                required
                value={edit.name ?? ''}
                onChange={(e) => {
                  const v = e.currentTarget.value;
                  setEdit((x) => x && { ...x, name: v });
                }}
              />
              <Select
                label="Type"
                value={edit.kind ?? 'skill'}
                onChange={(v) => setEdit((x) => x && { ...x, kind: v ?? 'skill' })}
                data={KIND}
                allowDeselect={false}
              />
            </SimpleGrid>
            <TextInput
              label="Group"
              description="Optional, for example Payroll or Customer care"
              maxLength={120}
              value={edit.group_name ?? ''}
              onChange={(e) => {
                const v = e.currentTarget.value;
                setEdit((x) => x && { ...x, group_name: v });
              }}
            />
            <Textarea
              label="Description"
              autosize
              minRows={2}
              value={edit.description ?? ''}
              onChange={(e) => {
                const v = e.currentTarget.value;
                setEdit((x) => x && { ...x, description: v });
              }}
            />
            <Text fw={600} size="sm">
              What each level looks like
            </Text>
            {[1, 2, 3, 4, 5].map((l) => (
              <TextInput key={l} label={`Level ${l}`} value={indicator(l)} onChange={(e) => setIndicator(l, e.currentTarget.value)} />
            ))}
            <TagsField
              label="Designations"
              description="Empty means every designation"
              value={edit.designations ?? []}
              onChange={(v) => setEdit((x) => x && { ...x, designations: v })}
            />
            <TagsField
              label="Grades"
              description="Empty means every grade"
              value={edit.grades ?? []}
              onChange={(v) => setEdit((x) => x && { ...x, grades: v })}
            />
            <Switch
              label="Active"
              checked={edit.active ?? true}
              onChange={(e) => {
                const v = e.currentTarget.checked;
                setEdit((x) => x && { ...x, active: v });
              }}
            />
            <Group justify="flex-end">
              <Button onClick={save} loading={busy} disabled={!edit.name?.trim()}>
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
      <Drawer opened={!!bulk} onClose={() => setBulk(null)} size="lg" title="Add KSAs in bulk">
        {bulk ? (
          <Stack gap="sm">
            <SimpleGrid cols={2}>
              <Select
                label="Type"
                value={bulk.kind}
                onChange={(v) => setBulk((x) => x && { ...x, kind: v ?? 'knowledge' })}
                data={KSA_KINDS}
                allowDeselect={false}
              />
              <TextInput
                label="Group"
                maxLength={120}
                value={bulk.group}
                onChange={(e) => {
                  const v = e.currentTarget.value;
                  setBulk((x) => x && { ...x, group: v });
                }}
              />
            </SimpleGrid>
            <Textarea
              label="Statements"
              description="One per line. A statement already in the library is skipped."
              autosize
              minRows={8}
              maxRows={20}
              value={bulk.lines}
              onChange={(e) => {
                const v = e.currentTarget.value;
                setBulk((x) => x && { ...x, lines: v });
              }}
            />
            <TagsField
              label="Designations"
              description="Empty means every designation"
              value={bulk.designations}
              onChange={(v) => setBulk((x) => x && { ...x, designations: v })}
            />
            <Group justify="flex-end">
              <Button onClick={saveBulk} loading={busy} disabled={!bulk.lines.trim()}>
                Add
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
    </Stack>
  );
}

/** Free-text list entry: type and press Enter. */
function TagsField({ label, description, value, onChange }) {
  const [text, setText] = useState('');
  const add = () => {
    const t = text.trim();
    if (t && !value.includes(t)) onChange([...value, t]);
    setText('');
  };
  return (
    <Stack gap={4}>
      <TextInput
        label={label}
        description={description}
        placeholder="Type and press Enter"
        value={text}
        onChange={(e) => setText(e.currentTarget.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            e.preventDefault();
            add();
          }
        }}
        onBlur={add}
      />
      {value.length ? (
        <Group gap={4}>
          {value.map((v) => (
            <Badge
              key={v}
              variant="light"
              rightSection={
                <ActionIcon
                  size="xs"
                  variant="transparent"
                  aria-label={`Remove ${v}`}
                  onClick={() => onChange(value.filter((x) => x !== v))}
                >
                  <IconTrash size={10} />
                </ActionIcon>
              }
            >
              {v}
            </Badge>
          ))}
        </Group>
      ) : null}
    </Stack>
  );
}
