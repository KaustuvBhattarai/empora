import { Button, Group, SegmentedControl, Select, Stack, Text, Textarea } from '@mantine/core';
import { IconPencil } from '@tabler/icons-react';
import { adToBs, bsMonthBounds } from '@/lib/bs-calendar';
import { useState } from 'react';
import { attendance as attendanceApi } from '../../api';
import { BsMonthPicker, DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { SectionTitle } from '../../components/PageHeader';
import { Drawer } from '../../components/Panel';
import { StatusBadge, StatusPill } from '../../components/StatusBadge';
import { addDays, fmtDateShort, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { CHOICES, STATES, STATE_LABEL, STATE_TONE, changedMoves, choiceOf, moveBody, punchText } from './overnight';

const punchList = (punches, day) =>
  punches.length ? (
    <Stack gap={2}>
      {punches.map((p) => (
        <Text key={p.id} size="sm" className="mono" style={{ whiteSpace: 'nowrap' }}>
          {punchText(p, day)}
        </Text>
      ))}
    </Stack>
  ) : (
    <Text size="sm" c="dimmed">
      —
    </Text>
  );

/**
 * Night shifts: RigoHR's Overnight Attendance Check. Date-wise, the people on a night shift that day, with a time issue,
 * or whose punches were moved; employee-wise, each day of a month for one person. Each row shows the punches of the day
 * before, the day and the day after; Edit assigns each punch to This day check-in, Previous day check-out or This day
 * check-out, and the days are recalculated. URL filters: `view` = date|employee, `date`, `employeeId`, `month` (BS
 * YYYY-MM) and `state` = all|time_issue|edited.
 */
export default function OvernightPage() {
  const yesterday = addDays(todayNpt(), -1);
  const now = adToBs(todayNpt());
  const [f, setF] = useUrlFilters({ view: 'date', date: '', employeeId: '', month: '', state: 'all' });
  const view = f.view === 'employee' ? 'employee' : 'date';
  const day = /^\d{4}-\d{2}-\d{2}$/.test(f.date) ? f.date : yesterday;
  const m = /^(\d{4})-(\d{2})$/.exec(f.month);
  const month = m ? { year: Number(m[1]), month: Number(m[2]) } : { year: now.year, month: now.month };
  const bounds = bsMonthBounds(month.year, month.month);
  const state = STATES.some((s) => s.value === f.state) ? f.state : 'all';
  const ready = view === 'date' || !!f.employeeId;
  const query = view === 'date' ? { date: day, state } : { employeeId: f.employeeId, from: bounds.startAd, to: bounds.endAd, state };
  const q = useQuery(() => attendanceApi.overnight(query), [JSON.stringify(query)], { enabled: ready });
  const [editing, setEditing] = useState(null);

  const columns = [
    view === 'date'
      ? {
          key: 'emp',
          header: 'Name',
          sticky: true,
          sortValue: (r) => r.name,
          render: (r) => (
            <div>
              <Text size="sm" fw={500}>
                {r.name}
              </Text>
              <Text size="xs" c="dimmed">
                {r.empCode}
              </Text>
            </div>
          ),
        }
      : { key: 'date', header: 'Date', sticky: true, nowrap: true, sortValue: (r) => r.date, render: (r) => fmtDateShort(r.date) },
    {
      key: 'shift',
      header: 'Shift',
      render: (r) =>
        r.shift ? (
          <div>
            <Text size="sm">{r.shift.name}</Text>
            <Text size="xs" c="dimmed" className="mono">
              {r.shift.start}–{r.shift.end}
            </Text>
          </div>
        ) : (
          '—'
        ),
    },
    { key: 'prev', header: 'Previous day', render: (r) => punchList(r.previous, addDays(r.date, -1)) },
    { key: 'this', header: 'This day', render: (r) => punchList(r.this, r.date) },
    { key: 'next', header: 'Next day', render: (r) => punchList(r.next, addDays(r.date, 1)) },
    { key: 'status', header: 'Status', render: (r) => <StatusBadge status={r.status} /> },
    {
      key: 'state',
      header: 'State',
      sortValue: (r) => r.state ?? '',
      render: (r) => (r.state ? <StatusPill tone={STATE_TONE[r.state]}>{STATE_LABEL[r.state]}</StatusPill> : '—'),
    },
    {
      key: 'act',
      header: '',
      align: 'right',
      render: (r) =>
        r.this.length || r.next.length ? (
          <Button
            size="xs"
            variant="default"
            leftSection={<IconPencil size={14} stroke={1.6} />}
            aria-label={`Edit the punches of ${r.name} on ${fmtDateShort(r.date)}`}
            onClick={() => setEditing(r)}
          >
            Edit
          </Button>
        ) : null,
    },
  ];

  return (
    <Stack gap="lg">
      <SectionTitle hint="Night-shift punches across midnight: the day before, the day and the day after. Move a punch to the day it belongs to; the days are recalculated.">
        Overnight attendance check
      </SectionTitle>
      <Group gap="sm" align="flex-end" wrap="wrap">
        <SegmentedControl
          value={view}
          onChange={(v) => setF({ view: v })}
          data={[
            { value: 'date', label: 'Date-wise' },
            { value: 'employee', label: 'Employee-wise' },
          ]}
        />
        {view === 'date' ? (
          <DateField label="Date" value={day} onChange={(v) => setF({ date: v && v !== yesterday ? v : '' })} maxDate={todayNpt()} />
        ) : (
          <>
            <EmployeePicker
              value={f.employeeId || null}
              onChange={(v) => setF({ employeeId: v ?? '' })}
              label="Employee"
              placeholder="Choose someone"
              style={{ flex: '1.3 1 200px', minWidth: 180 }}
            />
            <BsMonthPicker
              value={month}
              onChange={(v) =>
                setF({ month: v.year === now.year && v.month === now.month ? '' : `${v.year}-${String(v.month).padStart(2, '0')}` })
              }
            />
          </>
        )}
        <Select
          label="State"
          value={state}
          onChange={(v) => setF({ state: v ?? 'all' })}
          data={STATES}
          allowDeselect={false}
          style={{ flex: '0 1 150px' }}
        />
      </Group>
      <DataTable
        rows={ready ? (q.data?.rows ?? []) : []}
        rowKey={(r) => `${r.employeeId}|${r.date}`}
        caption="Overnight attendance"
        pageSize={50}
        loading={ready && q.loading}
        error={ready ? q.error : null}
        onRetry={q.reload}
        emptyTitle={ready ? 'Nothing to check' : 'Choose an employee'}
        emptyHint={
          ready
            ? 'Nobody on a night shift, with a time issue or with moved punches for this choice.'
            : 'Employee-wise shows each day of a month for one person.'
        }
        columns={columns}
      />
      <EditPunches
        row={editing}
        onClose={() => setEditing(null)}
        onSaved={() => {
          setEditing(null);
          q.reload();
        }}
      />
    </Stack>
  );
}

/** The edit sheet: each punch of the day and of the next day, placed as RigoHR places them, with one reason. */
function EditPunches({ row, onClose, onSaved }) {
  const [picks, setPicks] = useState({});
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const groups = row
    ? [
        { day: row.date, label: `This day, ${fmtDateShort(row.date)}`, punches: row.this },
        { day: addDays(row.date, 1), label: `Next day, ${fmtDateShort(addDays(row.date, 1))}`, punches: row.next },
      ].filter((g) => g.punches.length)
    : [];
  const moves = changedMoves(groups, picks);
  const close = () => {
    setPicks({});
    setReason('');
    setError(null);
    onClose();
  };
  const save = async () => {
    if (reason.trim().length < 3) {
      setError('Give a reason of at least 3 characters.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      for (const mv of moves) await attendanceApi.movePunch(mv.id, moveBody(mv.choice, mv.day, reason.trim()));
      toast.ok(
        moves.length === 1 ? 'Punch moved. The days are recalculated.' : `${moves.length} punches moved. The days are recalculated.`,
      );
      setPicks({});
      setReason('');
      onSaved();
    } catch (e) {
      setError(e?.message ?? 'The punch was not moved.');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened={!!row} onClose={close} title={row ? `${row.name}, ${fmtDateShort(row.date)}` : ''} size="md">
      <Stack gap="md">
        {groups.map((g) => (
          <Stack key={g.day} gap="xs">
            <Text size="sm" fw={600}>
              {g.label}
            </Text>
            {g.punches.map((p) => (
              <Group key={p.id} justify="space-between" wrap="nowrap" gap="sm">
                <Text size="sm" className="mono">
                  {p.time}
                </Text>
                <Select
                  aria-label={`Place of the ${p.time} punch`}
                  data={CHOICES}
                  value={picks[p.id] ?? choiceOf(p, g.day)}
                  placeholder="Not set"
                  onChange={(v) => v && setPicks((x) => ({ ...x, [p.id]: v }))}
                  allowDeselect={false}
                  w={220}
                />
              </Group>
            ))}
          </Stack>
        ))}
        <Textarea
          label="Reason"
          required
          value={reason}
          onChange={(e) => setReason(e.currentTarget.value)}
          placeholder="For example: night duty, the morning punch is the check-out"
          autosize
          minRows={2}
          maxLength={300}
        />
        {error ? (
          <Text size="sm" c="var(--hj-danger-text)" role="alert">
            {error}
          </Text>
        ) : null}
        <Group justify="flex-end" gap="xs">
          <Button variant="default" onClick={close} disabled={busy}>
            Cancel
          </Button>
          <Button onClick={save} loading={busy} disabled={!moves.length}>
            Save
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}
