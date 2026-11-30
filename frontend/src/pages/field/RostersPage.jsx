import {
  ActionIcon,
  Badge,
  Button,
  Chip,
  Group,
  Modal,
  MultiSelect,
  NativeSelect,
  Paper,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Tooltip,
} from '@mantine/core';
import { IconChevronLeft, IconChevronRight, IconCopy, IconSend, IconUsersGroup } from '@tabler/icons-react';
import { useMemo, useState } from 'react';
import { shifts as shiftApi } from '../../api';
import { field as fieldApi } from '../../api/field';
import { useAuth } from '../../auth/AuthProvider';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { EmptyState } from '../../components/EmptyState';
import { SectionTitle } from '../../components/PageHeader';
import { addDays, fmtDateShort, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const WD = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const weekday = (d) => new Date(`${d}T00:00:00Z`).getUTCDay();
const sundayOf = (d) => addDays(d, -weekday(d));
const SWAP_LABEL = {
  awaiting_colleague: 'Waiting for colleague',
  pending: 'Waiting for approval',
  approved: 'Approved',
  rejected: 'Not approved',
  declined: 'Declined',
  cancelled: 'Cancelled',
};

const MAX_CELLS = 5000; // PUT /shifts/roster takes at most this many cells at once

/** Every date from `from` to `to` (inclusive) whose weekday is in `weekdays`. */
function datesBetween(from, to, weekdays) {
  const out = [];
  for (let d = from; d && to && d <= to && out.length <= 400; d = addDays(d, 1)) if (weekdays.includes(weekday(d))) out.push(d);
  return out;
}

/**
 * Set one shift (or Off) for several people over a date range, optionally on some weekdays only: one PUT /shifts/roster,
 * all or nothing (a day payroll has locked refuses the whole change). No patterns or rotations: those are the Part 2
 * scheduling generator.
 */
function BulkRosterModal({ opened, onClose, onDone, employees, shiftList, initialFrom, initialTo, ownId }) {
  const [people, setPeople] = useState([]);
  const [from, setFrom] = useState(initialFrom);
  const [to, setTo] = useState(initialTo);
  const [days, setDays] = useState(['0', '1', '2', '3', '4', '5', '6']);
  const [shift, setShift] = useState(null);
  const [busy, setBusy] = useState(false);
  const choices = employees.filter((e) => e.id !== ownId).map((e) => ({ value: e.id, label: `${e.name_en} (${e.emp_code})` }));
  const dates = datesBetween(from, to, days.map(Number));
  const cells = people.length * dates.length;
  const tooMany = cells > MAX_CELLS;
  const send = async () => {
    setBusy(true);
    try {
      const shiftId = shift === 'off' ? null : shift;
      const r = await shiftApi.saveRoster(people.flatMap((employeeId) => dates.map((localDate) => ({ employeeId, localDate, shiftId }))));
      toast.ok(
        `${r.upserted} ${r.upserted === 1 ? 'cell' : 'cells'} set for ${people.length} ${people.length === 1 ? 'person' : 'people'}.`,
      );
      setPeople([]);
      onClose();
      onDone();
    } catch (e) {
      toast.err(e, 'Roster not changed');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title={<Text fw={600}>Assign a shift to several people</Text>} size="lg">
      <Stack gap="sm">
        <MultiSelect
          label="People"
          data={choices}
          value={people}
          onChange={setPeople}
          searchable
          clearable
          placeholder={people.length ? undefined : 'Choose people'}
          description={
            <Button
              variant="subtle"
              size="compact-xs"
              px={0}
              onClick={() => setPeople(people.length === choices.length ? [] : choices.map((c) => c.value))}
            >
              {people.length === choices.length ? 'Clear all' : `Everyone on this roster (${choices.length})`}
            </Button>
          }
        />
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <DateField label="From" value={from} onChange={(v) => setFrom(v || initialFrom)} {...(to ? { maxDate: to } : {})} />
          <DateField label="To" value={to} onChange={(v) => setTo(v || initialTo)} {...(from ? { minDate: from } : {})} />
        </SimpleGrid>
        <div>
          <Text size="sm" fw={500} mb={4}>
            On
          </Text>
          <Chip.Group multiple value={days} onChange={setDays}>
            <Group gap={6}>
              {WD.map((w, i) => (
                <Chip key={w} value={String(i)} size="xs">
                  {w}
                </Chip>
              ))}
            </Group>
          </Chip.Group>
        </div>
        <Select
          label="Shift"
          value={shift}
          onChange={setShift}
          placeholder="Choose a shift, or Off"
          data={[
            { value: 'off', label: 'Off (rostered day off)' },
            ...shiftList.map((s) => ({ value: s.id, label: `${s.code} ${s.start.slice(0, 5)}–${s.end.slice(0, 5)}` })),
          ]}
        />
        <Text size="sm" c={tooMany ? 'var(--hj-bad)' : 'dimmed'}>
          {tooMany
            ? `${cells.toLocaleString()} cells is more than ${MAX_CELLS.toLocaleString()} at once; pick fewer people or days.`
            : `${cells} ${cells === 1 ? 'cell' : 'cells'}: ${people.length} ${people.length === 1 ? 'person' : 'people'} × ${dates.length} ${dates.length === 1 ? 'day' : 'days'}. Cells already set are replaced; days payroll has locked refuse the change.`}
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!cells || tooMany || !shift} onClick={send}>
            Assign
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/**
 * Weekly roster: pick a shift (or off) per person per day. Blank cells follow the person's normal shift and weekly off.
 * Managers roster their own team, HR everyone, and nobody themselves: their own row is read-only here and refused by
 * the server (a day rostered off is never loss of pay). Publishing tells everyone on the roster.
 */
export default function RostersPage() {
  const { user } = useAuth();
  const [weekStart, setWeekStart] = useState(sundayOf(todayNpt()));
  const weekEnd = addDays(weekStart, 6);
  const days = useMemo(() => Array.from({ length: 7 }, (_, i) => addDays(weekStart, i)), [weekStart]);
  // Archived shifts still label the days they were on; only the others are offered.
  const shifts = useQuery(() => shiftApi.list({ archived: 'true' }), []);
  const roster = useQuery(() => shiftApi.roster(weekStart, weekEnd), [weekStart]);
  const swaps = useQuery(() => fieldApi.swaps({ scope: 'team', from: weekStart, to: addDays(weekStart, 34) }), [weekStart]);
  const [saving, setSaving] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const [bulk, setBulk] = useState(false);
  const allShifts = shifts.data?.shifts ?? [];
  const shiftList = allShifts.filter((s) => !s.archived_at);
  const byId = new Map(allShifts.map((s) => [s.id, s]));
  const cells = new Map((roster.data?.roster ?? []).map((r) => [`${r.employee_id}|${r.local_date.slice(0, 10)}`, r.shift_id]));

  const setCell = async (employeeId, date, value) => {
    const key = `${employeeId}|${date}`;
    setSaving(key);
    try {
      if (value === '') await shiftApi.clearRoster(employeeId, date);
      else await shiftApi.saveRoster([{ employeeId, localDate: date, shiftId: value === 'off' ? null : value }]);
      await roster.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setSaving(null);
    }
  };

  const employees = roster.data?.employees ?? [];
  return (
    <Stack gap="lg">
      <SectionTitle
        hint="Blank cells follow each person's normal shift. Changes save straight away; publish to let everyone know."
        actions={
          <Group gap="xs" wrap="wrap">
            <Group gap={4}>
              <ActionIcon variant="default" aria-label="Previous week" onClick={() => setWeekStart(addDays(weekStart, -7))}>
                <IconChevronLeft size={16} />
              </ActionIcon>
              <Text size="sm" fw={500} miw={170} ta="center">
                {fmtDateShort(weekStart)} to {fmtDateShort(weekEnd)}
              </Text>
              <ActionIcon variant="default" aria-label="Next week" onClick={() => setWeekStart(addDays(weekStart, 7))}>
                <IconChevronRight size={16} />
              </ActionIcon>
            </Group>
            <Button size="xs" variant="default" leftSection={<IconUsersGroup size={14} />} onClick={() => setBulk(true)}>
              Assign in bulk
            </Button>
            <Button size="xs" variant="default" leftSection={<IconCopy size={14} />} onClick={() => setConfirm('copy')}>
              Copy last week
            </Button>
            <Button size="xs" leftSection={<IconSend size={14} />} onClick={() => setConfirm('publish')}>
              Publish
            </Button>
          </Group>
        }
      >
        Roster
      </SectionTitle>

      {!roster.loading && employees.length === 0 ? (
        <EmptyState title="No one to roster" hint="People who report to you appear here. HR sees everyone." />
      ) : (
        <Paper withBorder>
          <ScrollArea viewportProps={{ tabIndex: 0, role: 'region', 'aria-label': 'Roster' }}>
            <Table miw={900} verticalSpacing={6} horizontalSpacing="sm" striped={false}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th style={{ position: 'sticky', left: 0, background: 'var(--mantine-color-body)', zIndex: 1 }}>Name</Table.Th>
                  {days.map((d) => (
                    <Table.Th key={d} style={{ background: d === todayNpt() ? 'var(--hj-hydro-soft)' : undefined }}>
                      <Text size="xs" c="dimmed">
                        {WD[weekday(d)]}
                      </Text>
                      <Text size="sm" fw={500}>
                        {fmtDateShort(d)}
                      </Text>
                    </Table.Th>
                  ))}
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {employees.map((e) => {
                  const def = e.default_shift_id ? byId.get(e.default_shift_id) : undefined;
                  const own = !!user?.employeeId && e.id === user.employeeId;
                  return (
                    <Table.Tr key={e.id}>
                      <Table.Td style={{ position: 'sticky', left: 0, background: 'var(--mantine-color-body)', zIndex: 1 }}>
                        <Text size="sm" fw={500}>
                          {e.name_en}
                        </Text>
                        <Text size="xs" c="dimmed">
                          {e.emp_code}
                        </Text>
                        {own ? (
                          <Text size="xs" c="dimmed">
                            Your manager or HR changes your roster
                          </Text>
                        ) : null}
                      </Table.Td>
                      {days.map((d) => {
                        const key = `${e.id}|${d}`;
                        const has = cells.has(key);
                        const v = has ? (cells.get(key) ?? 'off') : '';
                        const normal = e.weekly_off_days.includes(weekday(d)) ? 'Weekly off' : def ? `Normal (${def.code})` : 'Normal';
                        return (
                          <Table.Td key={d}>
                            <NativeSelect
                              size="xs"
                              value={v}
                              disabled={own || saving === key}
                              aria-label={`${e.name_en} on ${d}`}
                              styles={{ input: { fontWeight: has ? 600 : 400, color: v === 'off' ? 'var(--hj-muted)' : undefined } }}
                              onChange={(ev) => void setCell(e.id, d, ev.currentTarget.value)}
                              data={[
                                { value: '', label: normal },
                                { value: 'off', label: 'Off' },
                                ...shiftList
                                  .concat(byId.get(v)?.archived_at ? [byId.get(v)] : [])
                                  .map((s) => ({ value: s.id, label: `${s.code} ${s.start.slice(0, 5)}–${s.end.slice(0, 5)}` })),
                              ]}
                            />
                          </Table.Td>
                        );
                      })}
                    </Table.Tr>
                  );
                })}
              </Table.Tbody>
            </Table>
          </ScrollArea>
        </Paper>
      )}

      <div>
        <SectionTitle hint="Swaps your team asked for. Approve them in Approvals.">Shift swaps</SectionTitle>
        {(swaps.data?.swaps ?? []).length === 0 ? (
          <EmptyState compact title="No shift swaps" hint="When two people agree to swap a day it appears here and in Approvals." />
        ) : (
          <Paper withBorder>
            {(swaps.data?.swaps ?? []).map((s, i) => (
              <Group
                key={s.id}
                justify="space-between"
                px="md"
                py={10}
                wrap="wrap"
                style={i ? { borderTop: '1px solid var(--hj-line-soft)' } : undefined}
              >
                <div>
                  <Text size="sm">
                    {fmtDateShort(s.local_date)}: {s.requester_name} ⇄ {s.colleague_name}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {s.requester_shift_code ?? 'Off'} ⇄ {s.colleague_shift_code ?? 'Off'}
                    {s.reason ? ` · “${s.reason}”` : ''}
                  </Text>
                </div>
                <Tooltip label={s.decided_at ? `Decided ${fmtDateShort(s.decided_at.slice(0, 10))}` : 'Open'}>
                  <Badge variant="light" color={s.status === 'approved' ? 'teal' : s.status === 'pending' ? 'blue' : 'gray'}>
                    {SWAP_LABEL[s.status]}
                  </Badge>
                </Tooltip>
              </Group>
            ))}
          </Paper>
        )}
      </div>

      <BulkRosterModal
        key={weekStart}
        opened={bulk}
        onClose={() => setBulk(false)}
        onDone={() => void roster.reload()}
        employees={employees}
        shiftList={shiftList}
        initialFrom={weekStart}
        initialTo={weekEnd}
        ownId={user?.employeeId}
      />
      <ConfirmDialog
        opened={confirm === 'copy'}
        title="Copy last week"
        color="brand"
        confirmLabel="Copy"
        message={`Copy the roster of ${fmtDateShort(addDays(weekStart, -7))} to ${fmtDateShort(addDays(weekStart, -1))} onto this week? Cells already set this week are overwritten.`}
        onClose={() => setConfirm(null)}
        onConfirm={async () => {
          try {
            const r = await shiftApi.copyWeek(weekStart);
            toast.ok(`${r.copied} ${r.copied === 1 ? 'cell' : 'cells'} copied.`);
            setConfirm(null);
            await roster.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
      <ConfirmDialog
        opened={confirm === 'publish'}
        title="Publish roster"
        color="brand"
        confirmLabel="Publish"
        message={`Tell everyone on this roster about their shifts from ${fmtDateShort(weekStart)} to ${fmtDateShort(weekEnd)}?`}
        onClose={() => setConfirm(null)}
        onConfirm={async () => {
          try {
            const r = await shiftApi.publish(weekStart, weekEnd);
            toast.ok(`Roster published. ${r.notified} ${r.notified === 1 ? 'person was' : 'people were'} notified.`);
            setConfirm(null);
          } catch (e) {
            toast.err(e);
          }
        }}
      />
    </Stack>
  );
}
