import {
  ActionIcon,
  Badge,
  Button,
  Divider,
  Group,
  MultiSelect,
  NumberInput,
  Paper,
  Progress,
  Select,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
  Tooltip,
} from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { useDebouncedValue } from '@mantine/hooks';
import { IconPencil, IconPlus, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { performance as perfApi } from '../../api/performance';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { ErrorState, LoadingState } from '../../components/feedback';
import { StatusPill } from '../../components/StatusBadge';
import { fmtDateShort, fmtMoney, fmtTime } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

export const ICON = { size: 16, stroke: 1.6 };

export const PHASE_LABEL = {
  draft: 'Draft',
  self_review: 'Self review',
  manager_review: 'Manager review',
  peer_review: 'Peer review',
  calibration: 'Calibration',
  released: 'Released',
  closed: 'Closed',
};
export const PHASE_COLOR = {
  draft: 'gray',
  self_review: 'blue',
  manager_review: 'grape',
  peer_review: 'cyan',
  calibration: 'orange',
  released: 'green',
  closed: 'gray',
};

const PHASE_TONE = {
  draft: 'neutral',
  self_review: 'info',
  manager_review: 'info',
  peer_review: 'info',
  calibration: 'warning',
  released: 'success',
  closed: 'neutral',
};

export function PhaseBadge({ phase }) {
  return <StatusPill tone={PHASE_TONE[phase] ?? 'neutral'}>{PHASE_LABEL[phase] ?? phase}</StatusPill>;
}

/** "28 Ashwin, 10:30" in Nepal time. */
export function fmtDateTime(iso) {
  if (!iso) return '—';
  const npt = new Date(Date.parse(iso) + 345 * 60_000).toISOString().slice(0, 10);
  return `${fmtDateShort(npt)}, ${fmtTime(iso)}`;
}

/** A Nepal-time date and HH:MM as an ISO instant with the +05:45 offset. */
export function nptInstant(date, time) {
  return `${date}T${time.length === 5 ? `${time}:00` : time}+05:45`;
}

/** The Nepal-time date and HH:MM of an instant, for editing. */
export function splitNpt(iso) {
  const s = new Date(Date.parse(iso) + 345 * 60_000).toISOString();
  return { date: s.slice(0, 10), time: s.slice(11, 16) };
}

export function ratingLabel(n, labels) {
  if (n === null || n === undefined || n === '') return 'Not rated';
  const v = Number(n);
  const label = labels[Math.min(5, Math.max(1, Math.round(v))) - 1] ?? '';
  return `${Number.isInteger(v) ? v : v.toFixed(2)} · ${label}`;
}

/** 1–5 rating picker with the cycle's labels as tooltips. */
export function RatingPicker({ value, onChange, labels, disabled }) {
  return (
    <Group gap={4} wrap="nowrap">
      {[1, 2, 3, 4, 5].map((n) => (
        <Tooltip key={n} label={labels[n - 1]} withArrow>
          <Button
            size="compact-sm"
            variant={value === n ? 'filled' : 'default'}
            onClick={() => onChange(n)}
            disabled={!!disabled}
            aria-label={`${n}: ${labels[n - 1]}`}
            miw={34}
          >
            {n}
          </Button>
        </Tooltip>
      ))}
    </Group>
  );
}

export function GoalProgress({ value, size = 'sm' }) {
  const v = Math.round(Number(value));
  const color = v >= 100 ? 'green' : v >= 60 ? 'teal' : v >= 30 ? 'yellow' : 'orange';
  return (
    <Group gap="xs" wrap="nowrap">
      <Progress value={v} color={color} size={size} radius="xl" style={{ flex: 1, minWidth: 60 }} aria-label={`${v}% done`} />
      <Text size="xs" c="dimmed" w={36} ta="right" ff="monospace">
        {v}%
      </Text>
    </Group>
  );
}

export function krValue(k) {
  if (k.measure === 'boolean') return Number(k.current_value) >= 1 ? 'Done' : 'Not done';
  const f = (x) => (k.measure === 'currency' ? fmtMoney(String(x)) : Number(x).toLocaleString('en-US'));
  const unit = k.measure === 'percent' ? '%' : k.unit ? ` ${k.unit}` : '';
  return `${f(Number(k.current_value))}${unit} of ${f(Number(k.target_value))}${unit}`;
}

const CONFIDENCE = {
  1: { label: 'Off track', tone: 'danger' },
  2: { label: 'At risk', tone: 'warning' },
  3: { label: 'On track', tone: 'success' },
};
export function ConfidenceBadge({ value }) {
  const c = CONFIDENCE[value];
  if (!c) return null;
  return (
    <StatusPill size="sm" tone={c.tone}>
      {c.label}
    </StatusPill>
  );
}

const GOAL_STATUS_LABEL = { draft: 'Draft', completed: 'Completed', cancelled: 'Cancelled' };

/** One goal as a card: title, owner, due date, progress and its key results. */
export function GoalCard({ g, onOpen, showOwner }) {
  return (
    <Paper
      withBorder
      radius="lg"
      p="md"
      style={{ cursor: 'pointer' }}
      role="button"
      tabIndex={0}
      aria-label={`Open goal ${g.title}`}
      onClick={() => onOpen(g)}
      onKeyDown={(e) => {
        if (e.target !== e.currentTarget) return;
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onOpen(g);
        }
      }}
    >
      <Stack gap={8}>
        <Group justify="space-between" wrap="nowrap" align="flex-start">
          <div style={{ minWidth: 0 }}>
            <Text fw={600} size="sm" style={{ overflowWrap: 'anywhere' }}>
              {g.title}
            </Text>
            <Text size="xs" c="dimmed">
              {[
                showOwner && g.employee_name ? g.employee_name : null,
                g.scope === 'department' ? g.org_unit_name : g.scope === 'company' ? 'Company goal' : null,
                g.due_date ? `Due ${fmtDateShort(g.due_date)}` : null,
                Number(g.weight) > 0 ? `Weight ${Number(g.weight)}%` : null,
              ]
                .filter(Boolean)
                .join(' · ') || 'No due date'}
            </Text>
          </div>
          <Group gap={4} wrap="nowrap">
            {g.status !== 'active' ? (
              <StatusPill size="sm" tone={g.status === 'completed' ? 'success' : 'neutral'}>
                {GOAL_STATUS_LABEL[g.status] ?? g.status}
              </StatusPill>
            ) : null}
            <ConfidenceBadge value={g.last_checkin?.confidence} />
          </Group>
        </Group>
        <GoalProgress value={g.progress} />
        {g.key_results.length ? (
          <Stack gap={2}>
            {g.key_results.slice(0, 4).map((k) => (
              <Group key={k.id} justify="space-between" wrap="nowrap" gap="xs">
                <Text size="xs" style={{ overflowWrap: 'anywhere' }}>
                  {k.title}
                </Text>
                <Text size="xs" c="dimmed" style={{ flex: 'none' }}>
                  {krValue(k)}
                </Text>
              </Group>
            ))}
          </Stack>
        ) : null}
        {g.parent_title ? (
          <Text size="xs" c="dimmed">
            Supports: {g.parent_title}
          </Text>
        ) : null}
      </Stack>
    </Paper>
  );
}

const MEASURES = [
  { value: 'number', label: 'Number' },
  { value: 'percent', label: 'Percent' },
  { value: 'currency', label: 'Amount (NPR)' },
  { value: 'boolean', label: 'Done / not done' },
];

/** Create a goal: who it is for (self, a report, a department or the company), key results, alignment. */
export function GoalDrawer({ opened, onClose, onSaved, employees, allowCompany, defaultEmployeeId }) {
  const [scope, setScope] = useState('individual');
  const [employeeId, setEmployeeId] = useState(defaultEmployeeId ?? null);
  const [orgUnitId, setOrgUnitId] = useState(null);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [weight, setWeight] = useState('');
  const [dueDate, setDueDate] = useState(null);
  const [parentId, setParentId] = useState(null);
  const [krs, setKrs] = useState([]);
  const [busy, setBusy] = useState(false);
  const parents = useQuery(() => perfApi.goals({ scope: 'company' }), [opened], { enabled: opened });
  const depts = useQuery(() => perfApi.departments(), [opened], { enabled: opened && !!allowCompany });
  const reset = () => {
    setTitle('');
    setDescription('');
    setWeight('');
    setDueDate(null);
    setParentId(null);
    setKrs([]);
    setScope('individual');
  };
  const save = async () => {
    setBusy(true);
    try {
      await perfApi.createGoal({
        scope,
        title,
        description: description || null,
        weight: weight === '' ? 0 : weight,
        dueDate,
        parentId,
        ...(scope === 'individual' && employeeId ? { employeeId } : {}),
        ...(scope === 'department' ? { orgUnitId } : {}),
        keyResults: krs.filter((k) => k.title.trim()).map((k) => ({ ...k, unit: k.unit || null })),
      });
      toast.ok('Goal saved.');
      reset();
      onSaved();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const setKr = (i, patch) => setKrs((xs) => xs.map((k, j) => (j === i ? { ...k, ...patch } : k)));
  return (
    <Drawer opened={opened} onClose={onClose} title="New goal" position="right" size="lg">
      <Stack gap="sm">
        {allowCompany ? (
          <SegmentedControl
            value={scope}
            onChange={(v) => setScope(v)}
            data={[
              { value: 'individual', label: 'Person' },
              { value: 'department', label: 'Department' },
              { value: 'company', label: 'Company' },
            ]}
          />
        ) : null}
        {scope === 'individual' && employees ? (
          <Select
            label="For"
            placeholder="Myself"
            clearable
            searchable
            value={employeeId}
            onChange={setEmployeeId}
            data={employees.map((e) => ({ value: e.id, label: `${e.name_en}${e.designation ? `, ${e.designation}` : ''}` }))}
          />
        ) : null}
        {scope === 'department' ? (
          <Select
            label="Department"
            required
            value={orgUnitId}
            onChange={setOrgUnitId}
            data={(depts.data?.departments ?? []).map((d) => ({ value: d.id, label: d.name_en }))}
          />
        ) : null}
        <TextInput
          label="Goal"
          required
          placeholder="e.g. Cut month-end close to 3 days"
          value={title}
          onChange={(e) => setTitle(e.currentTarget.value)}
        />
        <Textarea label="Why it matters" autosize minRows={2} value={description} onChange={(e) => setDescription(e.currentTarget.value)} />
        <SimpleGrid cols={{ base: 1, xs: 2 }}>
          <DateField label="Due date" value={dueDate} onChange={setDueDate} />
          <NumberInput
            label="Weight in review (%)"
            min={0}
            max={100}
            value={weight}
            onChange={(v) => setWeight(v === '' ? '' : Number(v))}
          />
        </SimpleGrid>
        <Select
          label="Supports (optional)"
          clearable
          searchable
          value={parentId}
          onChange={setParentId}
          data={(parents.data?.goals ?? []).map((g) => ({
            value: g.id,
            label: `${g.scope === 'company' ? 'Company' : (g.org_unit_name ?? 'Department')}: ${g.title}`,
          }))}
        />
        <Divider label="Key results" labelPosition="left" />
        {krs.map((k, i) => (
          <Paper key={i} withBorder p="sm" radius="md">
            <Stack gap={6}>
              <Group gap="xs" wrap="nowrap" align="flex-end">
                <TextInput
                  style={{ flex: 1 }}
                  label="Key result"
                  placeholder="e.g. Close in 3 working days"
                  value={k.title}
                  onChange={(e) => setKr(i, { title: e.currentTarget.value })}
                />
                <ActionIcon
                  variant="subtle"
                  color="gray"
                  onClick={() => setKrs((xs) => xs.filter((_, j) => j !== i))}
                  aria-label="Remove key result"
                  mb={4}
                >
                  <IconTrash {...ICON} />
                </ActionIcon>
              </Group>
              <SimpleGrid cols={{ base: 2, sm: 4 }}>
                <Select
                  label="Measure"
                  value={k.measure}
                  onChange={(v) => setKr(i, { measure: v ?? 'number' })}
                  data={MEASURES}
                  allowDeselect={false}
                />
                {k.measure !== 'boolean' ? (
                  <>
                    <NumberInput label="Start" value={k.startValue} onChange={(v) => setKr(i, { startValue: Number(v) || 0 })} />
                    <NumberInput label="Target" value={k.targetValue} onChange={(v) => setKr(i, { targetValue: Number(v) || 0 })} />
                    {k.measure === 'number' ? (
                      <TextInput
                        label="Unit"
                        placeholder="days"
                        value={k.unit}
                        onChange={(e) => setKr(i, { unit: e.currentTarget.value })}
                      />
                    ) : null}
                  </>
                ) : null}
              </SimpleGrid>
            </Stack>
          </Paper>
        ))}
        <Button
          variant="default"
          leftSection={<IconPlus {...ICON} />}
          onClick={() => setKrs((xs) => [...xs, { title: '', measure: 'number', startValue: 0, targetValue: 100, unit: '' }])}
        >
          Add key result
        </Button>
        <Text size="xs" c="dimmed">
          Without key results, progress is updated by hand at each check-in.
        </Text>
        <Group justify="flex-end" mt="sm">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={save} loading={busy} disabled={!title.trim() || (scope === 'department' && !orgUnitId)}>
            Save goal
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

/**
 * The key results of a goal. Whoever may edit the goal adds, changes and removes them here (audit 04 §13 C10: the
 * API could, the screen could not); progress is worked out again after each change.
 */
function KeyResults({ goal, canEdit, onChanged }) {
  const [edit, setEdit] = useState(null);
  const [removing, setRemoving] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (patch) => setEdit((x) => x && { ...x, ...patch });
  const save = async () => {
    if (!edit?.title.trim()) return;
    setBusy(true);
    try {
      const numbers =
        edit.measure === 'boolean'
          ? {}
          : { startValue: Number(edit.startValue) || 0, targetValue: Number(edit.targetValue) || 0, unit: edit.unit?.trim() || null };
      if (edit.id) await perfApi.updateKeyResult(edit.id, { title: edit.title.trim(), ...numbers });
      else await perfApi.addKeyResult(goal.id, { title: edit.title.trim(), measure: edit.measure, ...numbers });
      toast.ok(edit.id ? 'Key result updated.' : 'Key result added.');
      setEdit(null);
      await onChanged();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const editable = canEdit && goal.status !== 'cancelled';
  return (
    <Stack gap={6}>
      {goal.key_results.map((k) =>
        edit?.id === k.id ? null : (
          <Paper key={k.id} withBorder radius="md" p="xs">
            <Group justify="space-between" wrap="nowrap">
              <Text size="sm">{k.title}</Text>
              <Group gap={4} wrap="nowrap" style={{ flex: 'none' }}>
                <Text size="xs" c="dimmed">
                  {krValue(k)}
                </Text>
                {editable ? (
                  <>
                    <ActionIcon
                      variant="subtle"
                      color="gray"
                      aria-label={`Change ${k.title}`}
                      onClick={() =>
                        setEdit({
                          id: k.id,
                          title: k.title,
                          measure: k.measure,
                          startValue: Number(k.start_value),
                          targetValue: Number(k.target_value),
                          unit: k.unit ?? '',
                        })
                      }
                    >
                      <IconPencil {...ICON} />
                    </ActionIcon>
                    <ActionIcon variant="subtle" color="gray" aria-label={`Remove ${k.title}`} onClick={() => setRemoving(k)}>
                      <IconTrash {...ICON} />
                    </ActionIcon>
                  </>
                ) : null}
              </Group>
            </Group>
          </Paper>
        ),
      )}
      {edit ? (
        <Paper withBorder radius="md" p="sm">
          <Stack gap={6}>
            <TextInput label="Key result" required value={edit.title} onChange={(e) => set({ title: e.currentTarget.value })} />
            <SimpleGrid cols={{ base: 2, sm: 4 }}>
              <Select
                label="Measure"
                value={edit.measure}
                onChange={(v) => set({ measure: v ?? 'number' })}
                data={MEASURES}
                allowDeselect={false}
                disabled={!!edit.id}
                {...(edit.id ? { description: 'Fixed once added' } : {})}
              />
              {edit.measure !== 'boolean' ? (
                <>
                  <NumberInput label="Start" value={edit.startValue} onChange={(v) => set({ startValue: v })} />
                  <NumberInput label="Target" value={edit.targetValue} onChange={(v) => set({ targetValue: v })} />
                  {edit.measure === 'number' ? (
                    <TextInput label="Unit" placeholder="days" value={edit.unit} onChange={(e) => set({ unit: e.currentTarget.value })} />
                  ) : null}
                </>
              ) : null}
            </SimpleGrid>
            <Group justify="flex-end" gap="xs">
              <Button size="xs" variant="default" onClick={() => setEdit(null)}>
                Cancel
              </Button>
              <Button size="xs" loading={busy} disabled={!edit.title.trim()} onClick={save}>
                {edit.id ? 'Save key result' : 'Add key result'}
              </Button>
            </Group>
          </Stack>
        </Paper>
      ) : editable && goal.key_results.length < 20 ? (
        <Group>
          <Button
            size="xs"
            variant="subtle"
            leftSection={<IconPlus {...ICON} />}
            onClick={() => setEdit({ title: '', measure: 'number', startValue: 0, targetValue: 100, unit: '' })}
          >
            Add key result
          </Button>
        </Group>
      ) : null}
      <ConfirmDialog
        opened={!!removing}
        onClose={() => setRemoving(null)}
        title="Remove this key result?"
        confirmLabel="Remove"
        message={`"${removing?.title ?? ''}" and its share of the goal's progress are removed. Past check-ins stay in the history.`}
        onConfirm={async () => {
          try {
            await perfApi.deleteKeyResult(removing.id);
            toast.ok('Key result removed.');
            setRemoving(null);
            await onChanged();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
    </Stack>
  );
}

/** Title, reason, due date and weight of a goal, for whoever may edit it (the API's goal update; status has its own buttons). */
function GoalDetailsForm({ goal, onDone, onCancel }) {
  const [f, setF] = useState({
    title: goal.title,
    description: goal.description ?? '',
    dueDate: goal.due_date ?? null,
    weight: Number(goal.weight) || 0,
  });
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      await perfApi.updateGoal(goal.id, {
        title: f.title.trim(),
        description: f.description.trim() || null,
        dueDate: f.dueDate || null,
        weight: Number(f.weight) || 0,
      });
      toast.ok('Goal updated.');
      await onDone();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Paper withBorder radius="md" p="sm">
      <Stack gap="xs">
        <TextInput label="Goal" required value={f.title} onChange={(e) => setF({ ...f, title: e.currentTarget.value })} />
        <Textarea
          label="Why it matters"
          autosize
          minRows={2}
          value={f.description}
          onChange={(e) => setF({ ...f, description: e.currentTarget.value })}
        />
        <SimpleGrid cols={{ base: 1, xs: 2 }}>
          <DateField label="Due date" value={f.dueDate} onChange={(v) => setF({ ...f, dueDate: v })} />
          <NumberInput
            label="Weight in review (%)"
            min={0}
            max={100}
            value={f.weight}
            onChange={(v) => setF({ ...f, weight: v === '' ? 0 : Number(v) })}
          />
        </SimpleGrid>
        <Group justify="flex-end" gap="xs">
          <Button size="xs" variant="default" onClick={onCancel}>
            Cancel
          </Button>
          <Button size="xs" loading={busy} disabled={!f.title.trim()} onClick={save}>
            Save goal
          </Button>
        </Group>
      </Stack>
    </Paper>
  );
}

/** Goal detail: key results with a check-in form, history, and the edit actions the viewer is allowed. */
export function GoalDetail({ goalId, onClose, onChanged }) {
  const q = useQuery(() => (goalId ? perfApi.goal(goalId) : Promise.resolve(null)), [goalId]);
  const [krId, setKrId] = useState(null);
  const [value, setValue] = useState('');
  const [progress, setProgress] = useState('');
  const [confidence, setConfidence] = useState('3');
  const [comment, setComment] = useState('');
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const d = q.data;
  const g = d?.goal;
  const reload = async () => {
    await q.reload();
    onChanged();
  };
  const checkin = async () => {
    if (!g) return;
    setBusy(true);
    try {
      const kr = g.key_results.find((k) => k.id === krId);
      await perfApi.checkin(g.id, {
        ...(krId ? { keyResultId: krId } : {}),
        ...(krId && value !== '' ? { value: kr?.measure === 'boolean' ? (value ? 1 : 0) : value } : {}),
        ...(!g.key_results.length && progress !== '' ? { progress } : {}),
        confidence: Number(confidence),
        ...(comment.trim() ? { comment } : {}),
      });
      toast.ok('Check-in saved.');
      setValue('');
      setProgress('');
      setComment('');
      await reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const setStatus = async (status) => {
    if (!g) return;
    try {
      await perfApi.updateGoal(g.id, { status });
      toast.ok(status === 'completed' ? 'Marked complete.' : 'Reopened.');
      await reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const cancel = async () => {
    if (!g) return;
    try {
      await perfApi.cancelGoal(g.id);
      toast.ok('Goal cancelled.');
      onChanged();
      onClose();
    } catch (e) {
      toast.err(e);
    }
  };
  const selectedKr = g?.key_results.find((k) => k.id === krId);
  return (
    <Drawer opened={!!goalId} onClose={onClose} title={g?.title ?? 'Goal'} position="right" size="lg">
      {!g ? (
        q.error ? (
          <ErrorState error={q.error} title="This goal could not be loaded" onRetry={() => void q.reload()} />
        ) : (
          <LoadingState label="Loading the goal" lines={3} />
        )
      ) : (
        <Stack gap="md">
          <Group gap="xs">
            <Badge variant="light">
              {g.scope === 'individual' ? g.employee_name : g.scope === 'company' ? 'Company' : g.org_unit_name}
            </Badge>
            {g.due_date ? (
              <Badge variant="light" color="gray">
                Due {fmtDateShort(g.due_date)}
              </Badge>
            ) : null}
            {Number(g.weight) > 0 ? (
              <Badge variant="light" color="gray">
                Weight {Number(g.weight)}%
              </Badge>
            ) : null}
            {g.status !== 'active' ? (
              <StatusPill tone={g.status === 'completed' ? 'success' : 'neutral'}>{GOAL_STATUS_LABEL[g.status] ?? g.status}</StatusPill>
            ) : null}
          </Group>
          {editing ? (
            <GoalDetailsForm
              goal={g}
              onCancel={() => setEditing(false)}
              onDone={async () => {
                setEditing(false);
                await reload();
              }}
            />
          ) : g.description ? (
            <Text size="sm">{g.description}</Text>
          ) : null}
          {d.canEdit && g.status !== 'cancelled' && !editing ? (
            <Group>
              <Button size="xs" variant="subtle" leftSection={<IconPencil {...ICON} />} onClick={() => setEditing(true)}>
                Edit goal
              </Button>
            </Group>
          ) : null}
          {g.parent_title ? (
            <Text size="sm" c="dimmed">
              Supports: {g.parent_title}
            </Text>
          ) : null}
          <GoalProgress value={g.progress} size="md" />
          <KeyResults goal={g} canEdit={d.canEdit} onChanged={reload} />
          {d.children.length ? (
            <Stack gap={4}>
              <Text size="sm" fw={600}>
                Goals supporting this
              </Text>
              {d.children.map((c) => (
                <Group key={c.id} justify="space-between">
                  <Text size="sm">{c.title}</Text>
                  <Text size="xs" c="dimmed">
                    {Math.round(Number(c.progress))}%
                  </Text>
                </Group>
              ))}
            </Stack>
          ) : null}
          {d.canEdit && g.status !== 'cancelled' ? (
            <Paper withBorder radius="md" p="sm">
              <Stack gap="xs">
                <Text fw={600} size="sm">
                  Check in
                </Text>
                {g.key_results.length ? (
                  <SimpleGrid cols={{ base: 1, xs: 2 }}>
                    <Select
                      label="Key result"
                      value={krId}
                      onChange={setKrId}
                      clearable
                      data={g.key_results.map((k) => ({ value: k.id, label: k.title }))}
                    />
                    {selectedKr?.measure === 'boolean' ? (
                      <Switch mt={28} label="Done" checked={value === 1} onChange={(e) => setValue(e.currentTarget.checked ? 1 : 0)} />
                    ) : (
                      <NumberInput label="New value" disabled={!krId} value={value} onChange={(v) => setValue(v === '' ? '' : Number(v))} />
                    )}
                  </SimpleGrid>
                ) : (
                  <NumberInput
                    label="Progress (%)"
                    min={0}
                    max={100}
                    value={progress}
                    onChange={(v) => setProgress(v === '' ? '' : Number(v))}
                  />
                )}
                <SegmentedControl
                  size="xs"
                  value={confidence}
                  onChange={setConfidence}
                  data={[
                    { value: '3', label: 'On track' },
                    { value: '2', label: 'At risk' },
                    { value: '1', label: 'Off track' },
                  ]}
                />
                <Textarea
                  placeholder="What changed? Any blockers?"
                  autosize
                  minRows={2}
                  value={comment}
                  onChange={(e) => setComment(e.currentTarget.value)}
                />
                <Group justify="space-between">
                  <Group gap="xs">
                    {g.status === 'active' ? (
                      <Button size="xs" variant="subtle" onClick={() => setStatus('completed')}>
                        Mark complete
                      </Button>
                    ) : (
                      <Button size="xs" variant="subtle" onClick={() => setStatus('active')}>
                        Reopen
                      </Button>
                    )}
                    <Button size="xs" variant="subtle" color="red" onClick={cancel}>
                      Cancel goal
                    </Button>
                  </Group>
                  <Button size="sm" onClick={checkin} loading={busy}>
                    Save check-in
                  </Button>
                </Group>
              </Stack>
            </Paper>
          ) : null}
          <Stack gap={6}>
            <Text fw={600} size="sm">
              History
            </Text>
            {d.checkins.length === 0 ? (
              <Text size="sm" c="dimmed">
                No check-ins yet.
              </Text>
            ) : (
              d.checkins.map((c) => (
                <Paper key={c.id} withBorder radius="md" p="xs">
                  <Group justify="space-between" wrap="nowrap" gap="xs">
                    <Text size="xs" c="dimmed">
                      {c.author_name ?? 'Someone'} · {fmtDateTime(c.created_at)}
                    </Text>
                    <Group gap={4}>
                      <ConfidenceBadge value={c.confidence} />
                      {c.progress !== null ? (
                        <Badge size="sm" variant="light" color="gray">
                          {Math.round(Number(c.progress))}%
                        </Badge>
                      ) : null}
                    </Group>
                  </Group>
                  {c.key_result_title ? (
                    <Text size="xs">
                      {c.key_result_title}
                      {c.value !== null ? `: ${Number(c.value).toLocaleString('en-US')}` : ''}
                    </Text>
                  ) : null}
                  {c.comment ? (
                    <Text size="sm" mt={2}>
                      {c.comment}
                    </Text>
                  ) : null}
                </Paper>
              ))
            )}
          </Stack>
        </Stack>
      )}
    </Drawer>
  );
}

const colleagueLabel = (c) => `${c.name_en}${c.designation ? `, ${c.designation}` : ''}`;

/**
 * Colleagues found as you type (audit 04 §13 E22): the search goes to the server, which answers with at most 500 names
 * and says when more match, so nobody past the first 500 alphabetically is out of reach. With `multiple` it picks
 * several (ids in `value`), otherwise one. People already picked keep their names while the search changes.
 */
export function useColleagueSearch(shownLabel) {
  const [search, setSearch] = useState('');
  const [typed] = useDebouncedValue(search.trim(), 250);
  // A single pick shows the chosen name in the search box; that is not a search.
  const needle = shownLabel && typed === shownLabel ? '' : typed;
  const q = useQuery(() => perfApi.colleagues(needle || undefined), [needle]);
  return { search, setSearch, list: q.data?.colleagues ?? [], more: !!q.data?.more, loading: q.loading };
}

/** Pick colleagues (feedback givers, peer reviewers). */
export function ColleaguePicker({ value, onChange, exclude = [], label = 'Colleagues', max = 10, multiple = true, ...rest }) {
  const [known, setKnown] = useState({});
  const { search, setSearch, list, more } = useColleagueSearch(!multiple && value ? known[value] : null);
  const picked = multiple ? (value ?? []) : value ? [value] : [];
  const options = [
    ...picked.filter((id) => !list.some((c) => c.id === id)).map((id) => ({ value: id, label: known[id] ?? 'Selected colleague' })),
    ...list.filter((c) => !exclude.includes(c.id)).map((c) => ({ value: c.id, label: colleagueLabel(c) })),
  ];
  const remember = (ids) =>
    setKnown((k) => ({ ...k, ...Object.fromEntries(list.filter((c) => ids.includes(c.id)).map((c) => [c.id, colleagueLabel(c)])) }));
  const common = {
    label,
    searchable: true,
    searchValue: search,
    onSearchChange: setSearch,
    // The server has already searched names, codes and designations; do not filter its answer again on the label.
    filter: ({ options: o }) => o,
    data: options,
    nothingFoundMessage: search.trim() ? 'Nobody by that name' : 'Type a name to search',
    ...(more ? { description: 'Showing the first 500 matches. Type more of the name to narrow it.' } : {}),
    ...rest,
  };
  if (!multiple)
    return (
      <Select
        {...common}
        clearable
        value={value ?? null}
        onChange={(v) => {
          if (v) remember([v]);
          onChange(v);
        }}
      />
    );
  return (
    <MultiSelect
      {...common}
      value={picked}
      maxValues={max}
      onChange={(ids) => {
        remember(ids);
        onChange(ids);
      }}
    />
  );
}

export function Section({ title, hint, actions, children }) {
  return (
    <Stack gap="sm">
      <Group justify="space-between" align="flex-end" wrap="wrap" gap="xs">
        <div>
          <Text fw={600}>{title}</Text>
          {hint ? (
            <Text size="sm" c="dimmed">
              {hint}
            </Text>
          ) : null}
        </div>
        {actions}
      </Group>
      {children}
    </Stack>
  );
}
