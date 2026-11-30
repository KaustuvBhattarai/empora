import {
  ActionIcon,
  Button,
  Group,
  Menu,
  Modal,
  NumberInput,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Tabs,
  Text,
  TextInput,
} from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconArchive, IconArchiveOff, IconDots, IconHistory, IconPencil, IconPlus, IconTrash, IconUserPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { shifts as shiftApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { dualDate, minutesToHm, todayNpt } from '../../lib/format';
import { SHIFT_KINDS, breakTimesPaired, cutoffInsideShift, kindForHours, middleOfShift, shiftSavedMessage } from '../../lib/shiftHours';
import { periodLabel } from '../../lib/workCategory';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { WorkCategoryPanel } from './WorkCategoryPanel';

const ICON = { size: 16, stroke: 1.6 };

const blank = {
  code: '',
  nameEn: '',
  nameNe: '',
  start: '10:00',
  end: '18:00',
  graceInMin: 15,
  graceOutMin: 0,
  earlyInWindowMin: 60,
  lateOutWindowMin: 120,
  breakMinutes: 0,
  halfDayThresholdMin: 240,
  absentThresholdMin: 120,
  pairingMode: 'alternating',
  roundingMin: 0,
  roundingDirection: 'nearest',
  halfDayCutoff: '',
  breakStart: '',
  breakEnd: '',
  kind: 'regular',
  targetMin: null,
  isDefault: false,
};

const KIND_LABEL = Object.fromEntries(SHIFT_KINDS.map((k) => [k.value, k.label]));
const bsLong = (d) => dualDate(d).bsLong;

const toForm = (s) => ({
  id: s.id,
  code: s.code,
  nameEn: s.name_en,
  nameNe: s.name_ne ?? '',
  start: s.start.slice(0, 5),
  end: s.end.slice(0, 5),
  graceInMin: s.grace_in_min,
  graceOutMin: s.grace_out_min,
  earlyInWindowMin: s.early_in_window_min,
  lateOutWindowMin: s.late_out_window_min,
  breakMinutes: s.break_minutes,
  halfDayThresholdMin: s.half_day_threshold_min,
  absentThresholdMin: s.absent_threshold_min,
  pairingMode: s.pairing_mode,
  roundingMin: s.rounding_min,
  roundingDirection: s.rounding_direction,
  halfDayCutoff: s.half_day_cutoff ?? '',
  breakStart: s.break_start ?? '',
  breakEnd: s.break_end ?? '',
  kind: s.kind ?? 'regular',
  targetMin: s.target_min ?? null,
  isDefault: !!s.is_default,
  archived: !!s.archived_at,
  // New hours and rules apply from this date (RigoHR Office Time "Starting from"); earlier days keep theirs.
  from: todayNpt(),
});

export default function ShiftsPage() {
  const [view, setView] = useUrlFilters({ tab: 'shifts', archived: '' });
  const showArchived = view.archived === 'true';
  const q = useQuery(() => shiftApi.list(showArchived ? { archived: 'true' } : undefined), [showArchived]);
  const live = (q.data?.shifts ?? []).filter((s) => !s.archived_at);
  const [edit, setEdit] = useState(null);
  const [historyOf, setHistoryOf] = useState(null);
  const history = useQuery(() => (historyOf ? shiftApi.versions(historyOf.id) : Promise.resolve(null)), [historyOf?.id]);
  const [del, setDel] = useState(null);
  const [assign, setAssign] = useState(null);
  const [assignEmp, setAssignEmp] = useState(null);
  const [assignFrom, setAssignFrom] = useState(todayNpt());
  const [busy, setBusy] = useState(false);
  const n = (k) => ({ value: edit?.[k], onChange: (v) => setEdit((e) => e && { ...e, [k]: Number(v) }), min: 0, suffix: ' min' });
  // Regular and Overnight follow the hours; Flexi stays.
  const setTimes = (patch) =>
    setEdit((e) => {
      if (!e) return e;
      const next = { ...e, ...patch };
      return { ...next, kind: kindForHours(next.start, next.end, next.kind) };
    });
  const save = async () => {
    if (!edit) return;
    setBusy(true);
    try {
      const { id, from, archived, ...form } = edit;
      // An empty cut-off means the middle of the shift; empty break times mean no set break.
      const body = {
        ...form,
        halfDayCutoff: form.halfDayCutoff || null,
        breakStart: form.breakStart || null,
        breakEnd: form.breakEnd || null,
      };
      if (archived) delete body.isDefault;
      if (id) {
        const r = await shiftApi.update(id, { ...body, from });
        toast.ok(shiftSavedMessage(r, bsLong));
      } else {
        await shiftApi.create(body);
        toast.ok('Shift saved.');
      }
      setEdit(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const setArchived = async (s, on) => {
    try {
      await shiftApi.update(s.id, { archived: on });
      toast.ok(on ? `${s.name_en} archived.` : `${s.name_en} restored.`);
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack gap="lg">
      <PageHeader
        title="Shifts"
        subtitle="Working hours and the rules used to mark people late, half day or absent."
        actions={
          <Button leftSection={<IconPlus {...ICON} />} onClick={() => setEdit({ ...blank })}>
            New shift
          </Button>
        }
      />
      <Tabs value={view.tab === 'work-category' ? 'work-category' : 'shifts'} onChange={(v) => setView({ tab: v ?? 'shifts' })}>
        <Tabs.List>
          <Tabs.Tab value="shifts">Office shifts</Tabs.Tab>
          <Tabs.Tab value="work-category">Employee work category</Tabs.Tab>
        </Tabs.List>
      </Tabs>
      {view.tab === 'work-category' ? <WorkCategoryPanel shifts={live} onChanged={q.reload} /> : null}
      {view.tab === 'work-category' ? null : (
        <Group justify="flex-end">
          <Switch
            label="Show archived"
            checked={showArchived}
            onChange={(e) => setView({ archived: e.currentTarget.checked ? 'true' : '' })}
          />
        </Group>
      )}
      {view.tab === 'work-category' ? null : (
        <DataTable
          rows={q.data?.shifts ?? []}
          rowKey={(s) => s.id}
          loading={q.loading}
          error={q.error}
          emptyTitle="No shifts yet"
          emptyHint="Create your first shift. Most companies start with a general 10:00 – 18:00 shift."
          onRowClick={(s) => setEdit(toForm(s))}
          columns={[
            {
              key: 'name',
              header: 'Shift',
              render: (s) => (
                <>
                  <Text size="sm" fw={500}>
                    {s.name_en}
                  </Text>
                  <Text size="xs" c="dimmed">
                    <Text span ff="monospace" inherit>
                      {s.code}
                    </Text>
                    {` · ${KIND_LABEL[s.kind] ?? 'Regular'}`}
                    {s.is_default ? ' · Default shift' : ''}
                  </Text>
                  {s.archived_at ? (
                    <StatusPill tone="neutral" size="sm">
                      Archived
                    </StatusPill>
                  ) : null}
                </>
              ),
            },
            {
              key: 'time',
              header: 'Hours',
              render: (s) => (
                <>
                  <Text size="sm" className="num" fw={500}>
                    {s.start.slice(0, 5)} – {s.end.slice(0, 5)}
                    {s.crosses_midnight ? (
                      <Text span size="xs" c="dimmed">
                        {' '}
                        next day
                      </Text>
                    ) : null}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {s.grace_in_min} min grace{s.break_minutes > 0 ? `, ${s.break_minutes} min break` : ''}
                    {s.break_start ? ` (${s.break_start} – ${s.break_end})` : ''}
                  </Text>
                </>
              ),
            },
            {
              key: 'thr',
              header: 'Half day / absent under',
              render: (s) => (
                <Text size="sm" c="dimmed" className="num">
                  {minutesToHm(s.half_day_threshold_min)} / {minutesToHm(s.absent_threshold_min)}
                </Text>
              ),
            },
            {
              key: 'cut',
              header: 'Half-day leave cut-off',
              render: (s) => (
                <Text size="sm" c="dimmed" className="num">
                  {s.half_day_cutoff_in_use ?? '—'}
                  {s.half_day_cutoff ? '' : ' (middle)'}
                </Text>
              ),
            },
            { key: 'n', header: 'Employees', render: (s) => <span className="num">{s.assigned_employees}</span>, align: 'right' },
            {
              key: 'a',
              header: '',
              align: 'right',
              width: 56,
              render: (s) => (
                <Group justify="flex-end" onClick={(e) => e.stopPropagation()}>
                  <Menu position="bottom-end" withinPortal>
                    <Menu.Target>
                      <ActionIcon variant="subtle" color="gray" aria-label="Shift actions">
                        <IconDots {...ICON} />
                      </ActionIcon>
                    </Menu.Target>
                    <Menu.Dropdown>
                      <Menu.Item leftSection={<IconPencil {...ICON} />} onClick={() => setEdit(toForm(s))}>
                        Edit shift
                      </Menu.Item>
                      <Menu.Item leftSection={<IconHistory {...ICON} />} onClick={() => setHistoryOf(s)}>
                        Hours history
                      </Menu.Item>
                      {s.archived_at ? (
                        <Menu.Item leftSection={<IconArchiveOff {...ICON} />} onClick={() => setArchived(s, false)}>
                          Restore shift
                        </Menu.Item>
                      ) : (
                        <>
                          <Menu.Item leftSection={<IconUserPlus {...ICON} />} onClick={() => setAssign(s)}>
                            Assign to employee
                          </Menu.Item>
                          <Menu.Item leftSection={<IconArchive {...ICON} />} onClick={() => setArchived(s, true)}>
                            Archive shift
                          </Menu.Item>
                        </>
                      )}
                      <Menu.Divider />
                      <Menu.Item color="red" leftSection={<IconTrash {...ICON} />} onClick={() => setDel(s)}>
                        Delete shift
                      </Menu.Item>
                    </Menu.Dropdown>
                  </Menu>
                </Group>
              ),
            },
          ]}
        />
      )}

      <Drawer
        opened={!!edit}
        onClose={() => setEdit(null)}
        size="md"
        title={<Text fw={600}>{edit?.id ? `Edit ${edit.nameEn || edit.code}` : 'New shift'}</Text>}
      >
        {edit ? (
          <Stack gap="lg">
            <div>
              <SectionTitle>Basics</SectionTitle>
              <SimpleGrid cols={{ base: 1, sm: 2 }}>
                <TextInput
                  label="Code"
                  value={edit.code}
                  onChange={(e) => setEdit({ ...edit, code: e.currentTarget.value.toUpperCase() })}
                  required
                />
                <TextInput
                  label="Name"
                  value={edit.nameEn}
                  onChange={(e) => setEdit({ ...edit, nameEn: e.currentTarget.value })}
                  required
                />
                <TextInput
                  label="Starts at"
                  placeholder="HH:MM"
                  value={edit.start}
                  onChange={(e) => setTimes({ start: e.currentTarget.value })}
                />
                <TextInput
                  label="Ends at"
                  placeholder="HH:MM"
                  description="Earlier than the start means an overnight shift"
                  value={edit.end}
                  onChange={(e) => setTimes({ end: e.currentTarget.value })}
                />
              </SimpleGrid>
              <Stack gap={4} mt="md">
                <Text size="sm" fw={500}>
                  Shift type
                </Text>
                <SegmentedControl
                  data={SHIFT_KINDS}
                  value={edit.kind}
                  onChange={(v) => setEdit({ ...edit, kind: v === 'flexi' ? 'flexi' : kindForHours(edit.start, edit.end, v) })}
                />
                <Text size="xs" c="dimmed">
                  Regular and Overnight follow the hours.
                </Text>
              </Stack>
              {edit.kind === 'flexi' ? (
                <NumberInput
                  mt="md"
                  label="Target hours a day"
                  description="Settled each month in Remote and flexi. Empty: the shift's length less its break."
                  min={0.5}
                  max={24}
                  step={0.5}
                  decimalScale={2}
                  value={edit.targetMin ? edit.targetMin / 60 : ''}
                  onChange={(v) => setEdit({ ...edit, targetMin: v === '' ? null : Math.round(Number(v) * 60) })}
                />
              ) : null}
              <Switch
                mt="md"
                label="Default shift"
                description="Given to new employees who are added without a shift."
                checked={edit.isDefault}
                disabled={edit.archived}
                onChange={(e) => setEdit({ ...edit, isDefault: e.currentTarget.checked })}
              />
            </div>
            {edit.id ? (
              <div>
                <SectionTitle>Applies from</SectionTitle>
                <DateField
                  label="New hours and rules from"
                  description="Days before this date keep the hours they were measured with."
                  value={edit.from}
                  onChange={(v) => setEdit({ ...edit, from: v || todayNpt() })}
                  required
                />
              </div>
            ) : null}
            <div>
              <SectionTitle>Grace and windows</SectionTitle>
              <SimpleGrid cols={{ base: 1, sm: 2 }}>
                <NumberInput label="Grace on arrival" description="Late if clock-in is after start plus grace" {...n('graceInMin')} />
                <NumberInput label="Grace on leaving" {...n('graceOutMin')} />
                <NumberInput label="Early clock-in window" description="How early a clock-in still counts" {...n('earlyInWindowMin')} />
                <NumberInput label="Late clock-out window" description="How late a clock-out still counts" {...n('lateOutWindowMin')} />
                <NumberInput
                  label="Fixed break"
                  description="30 min after 5 h (Sec 28(2)); 0 measures it from punches"
                  {...n('breakMinutes')}
                />
                <div />
                <TextInput
                  label="Break starts"
                  placeholder="HH:MM"
                  description="Optional"
                  value={edit.breakStart}
                  error={breakTimesPaired(edit.breakStart, edit.breakEnd) ? null : 'Give both break times or neither'}
                  onChange={(e) => setEdit({ ...edit, breakStart: e.currentTarget.value })}
                />
                <TextInput
                  label="Break ends"
                  placeholder="HH:MM"
                  description="Optional"
                  value={edit.breakEnd}
                  onChange={(e) => setEdit({ ...edit, breakEnd: e.currentTarget.value })}
                />
              </SimpleGrid>
            </div>
            <div>
              <SectionTitle>Thresholds</SectionTitle>
              <SimpleGrid cols={{ base: 1, sm: 2 }}>
                <NumberInput label="Half day if worked under" {...n('halfDayThresholdMin')} />
                <NumberInput label="Absent if worked under" {...n('absentThresholdMin')} />
                <TextInput
                  label="Half-day leave cut-off"
                  placeholder={middleOfShift(edit.start, edit.end) ?? 'HH:MM'}
                  description={`Where a half-day leave splits the shift. Empty uses the middle (${middleOfShift(edit.start, edit.end) ?? '—'}).`}
                  value={edit.halfDayCutoff}
                  error={cutoffInsideShift(edit.start, edit.end, edit.halfDayCutoff) ? null : 'Must fall inside the shift'}
                  onChange={(e) => setEdit({ ...edit, halfDayCutoff: e.currentTarget.value })}
                />
              </SimpleGrid>
            </div>
            <div>
              <SectionTitle>Punch handling</SectionTitle>
              <SimpleGrid cols={{ base: 1, sm: 2 }}>
                <Select
                  label="Pairing"
                  description="How punches become in/out pairs"
                  value={edit.pairingMode}
                  onChange={(v) => v && setEdit({ ...edit, pairingMode: v })}
                  allowDeselect={false}
                  data={[
                    { value: 'alternating', label: 'Alternating in/out' },
                    { value: 'strict_log_type', label: 'Use device direction' },
                    { value: 'first_last', label: 'First in to last out' },
                  ]}
                />
                <NumberInput label="Round worked time to" description="0 turns rounding off" {...n('roundingMin')} />
                <Select
                  label="Rounding direction"
                  value={edit.roundingDirection}
                  onChange={(v) => v && setEdit({ ...edit, roundingDirection: v })}
                  allowDeselect={false}
                  data={[
                    { value: 'nearest', label: 'Nearest' },
                    { value: 'down', label: 'Down' },
                    { value: 'up', label: 'Up' },
                  ]}
                />
              </SimpleGrid>
            </div>
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setEdit(null)}>
                Cancel
              </Button>
              <Button loading={busy} onClick={save}>
                Save shift
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>

      <Drawer
        opened={!!historyOf}
        onClose={() => setHistoryOf(null)}
        size="lg"
        title={<Text fw={600}>{historyOf ? `Hours history of ${historyOf.name_en}` : 'Hours history'}</Text>}
      >
        <DataTable
          rows={history.data?.versions ?? []}
          rowKey={(v) => v.id ?? 'always'}
          loading={history.loading}
          error={history.error}
          emptyTitle="No hours yet"
          emptyHint="The shift's hours appear here."
          columns={[
            { key: 'period', header: 'Period', render: (v) => periodLabel(v.from, v.to) },
            {
              key: 'hours',
              header: 'Hours',
              render: (v) => (
                <span className="num">
                  {v.start_time} – {v.end_time}
                </span>
              ),
            },
            { key: 'grace', header: 'Grace', render: (v) => `${v.grace_in_min} min` },
            {
              key: 'cut',
              header: 'Half-day leave cut-off',
              render: (v) => v.half_day_cutoff ?? `${middleOfShift(v.start_time, v.end_time) ?? '—'} (middle)`,
            },
            {
              key: 'now',
              header: '',
              render: (v) =>
                v.current ? (
                  <StatusPill tone="success" size="sm">
                    Current
                  </StatusPill>
                ) : null,
            },
          ]}
        />
      </Drawer>

      <Modal opened={!!assign} onClose={() => setAssign(null)} title={`Assign ${assign?.name_en ?? ''}`} centered>
        <Stack>
          <EmployeePicker value={assignEmp} onChange={setAssignEmp} required />
          <DateField label="Starting from" value={assignFrom} onChange={setAssignFrom} required />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setAssign(null)}>
              Cancel
            </Button>
            <Button
              disabled={!assignEmp || !assignFrom}
              onClick={async () => {
                if (!assign || !assignEmp || !assignFrom) return;
                try {
                  const r = await shiftApi.assign(assignEmp, assign.id, assignFrom);
                  const past = r?.recalculated ? ` ${r.recalculated} day(s) are being recalculated.` : '';
                  const kept = r?.locked ? ` ${r.locked} day(s) locked by payroll were left as they are.` : '';
                  toast.ok(`Shift assigned.${past}${kept}`);
                  setAssign(null);
                  await q.reload();
                } catch (e) {
                  toast.err(e);
                }
              }}
            >
              Assign shift
            </Button>
          </Group>
        </Stack>
      </Modal>
      <ConfirmDialog
        opened={!!del}
        onClose={() => setDel(null)}
        title={`Delete ${del?.name_en ?? 'shift'}?`}
        confirmLabel="Delete shift"
        message={
          Number(del?.assigned_employees ?? 0) > 0
            ? `${del?.assigned_employees} employee(s) are on this shift. Move them to another shift first, otherwise the delete is refused.`
            : 'Nobody is on this shift. Past attendance keeps its data.'
        }
        onConfirm={async () => {
          if (!del) return;
          try {
            await shiftApi.remove(del.id);
            toast.ok('Shift deleted.');
            await q.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
    </Stack>
  );
}
