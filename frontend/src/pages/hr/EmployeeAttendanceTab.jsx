import { ActionIcon, Button, Group, Modal, Paper, SegmentedControl, Select, Stack, Text, Tooltip } from '@mantine/core';
import { IconCalendarPlus, IconChevronLeft, IconChevronRight, IconClockEdit, IconFileDownload } from '@tabler/icons-react';
import { useMemo, useState } from 'react';
import { attendance as attApi, shifts as shiftApi } from '../../api';
import { useAuth } from '../../auth/AuthProvider';
import { AttendanceCalendar } from '../../components/AttendanceCalendar';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { liveStatus, statusLabel } from '../../components/StatusBadge';
import { AssignTimeForm } from '../../components/TimeLines';
import { bsMonthBounds, formatBs } from '@/lib/bs-calendar';
import { bsMonthGrid, holidayMap, nextMonth, prevMonth, safe } from '../../lib/bs';
import { bsMonthLabel, fmtDateLong, minutesToHm, splitNpt, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { LeaveApplyForm } from '../employee/LeavePage';

/** RigoHR's type filter of Employee Attendance Check, with its counts' names. */
const TYPES = [
  { value: 'present', label: 'Present days', count: 'present' },
  { value: 'leave', label: 'Leave days', count: 'leave' },
  { value: 'absent', label: 'Absent days', count: 'absent' },
  { value: 'time_issue', label: 'Time issue days', count: 'timeIssue' },
  { value: 'late', label: 'Late in', count: 'late' },
  { value: 'early_out', label: 'Early out', count: 'earlyOut' },
];

const hhmm = (iso) => splitNpt(iso)?.time ?? '';
const bsIso = (ad) => {
  const b = ad ? safe(ad) : null;
  return b ? formatBs(b) : ad;
};

/** RigoHR's Att. state in words: "Late in: 12m", "Early out: 5m", "Missing check-out". */
function dayState(d, status) {
  const parts = [];
  if (d.late_min > 0) parts.push(`Late in: ${d.late_min}m`);
  if (d.early_min > 0) parts.push(`Early out: ${d.early_min}m`);
  if (status === 'Incomplete') parts.push(d.first_in ? 'Missing check-out' : 'Missing check-in');
  return parts.join(', ');
}

/**
 * An employee's record › Attendance (RigoHR's Employee Attendance Check): a BS month as the employee's own calendar
 * shows it, or as a list with RigoHR's columns; the counts (Total days, Present, Leave, Absent, Time issue, Late in,
 * Early out) pick the days of that type; each day can be fixed (Assign time, filled in with what the device recorded)
 * or given leave on the employee's behalf. Managers see this only for their own team (the server checks).
 */
export function EmployeeAttendanceTab({ employeeId }) {
  const { hasRole } = useAuth();
  const todayIso = todayNpt();
  const todayBs = safe(todayIso);
  const [ym, setYm] = useState({ year: todayBs?.year ?? 2083, month: todayBs?.month ?? 1 });
  const [view, setView] = useState('calendar');
  const [type, setType] = useState(null);
  const [selected, setSelected] = useState(null);
  const [fixing, setFixing] = useState(null);
  const [leaveOn, setLeaveOn] = useState(null);
  const [downloading, setDownloading] = useState(false);
  const bounds = useMemo(() => {
    try {
      return bsMonthBounds(ym.year, ym.month);
    } catch {
      return null;
    }
  }, [ym]);
  const range = bounds ? { employeeId, from: bounds.startAd, to: bounds.endAd } : null;
  const all = useQuery(() => attApi.check(range), [employeeId, bounds?.startAd], { enabled: !!range });
  const typed = useQuery(() => (type ? attApi.check({ ...range, type }) : Promise.resolve(null)), [employeeId, bounds?.startAd, type], {
    enabled: !!range,
  });
  const cal = useQuery(() => shiftApi.calendar(bounds.startAd, bounds.endAd, employeeId), [employeeId, bounds?.startAd], {
    enabled: !!range,
  });

  const days = all.data?.days ?? [];
  const byDate = new Map(days.map((d) => [d.local_date, d]));
  const picked = new Set((typed.data?.days ?? []).map((d) => d.local_date));
  const holidays = holidayMap(cal.data?.days);
  const offByDate = new Map((cal.data?.days ?? []).map((d) => [d.date, d.weeklyOff]));
  const offKey = (cal.data?.weeklyOffDays ?? [6]).join(',');
  const grid = useMemo(() => {
    try {
      return bsMonthGrid(ym.year, ym.month, offKey ? offKey.split(',').map(Number) : []);
    } catch {
      return [];
    }
  }, [ym, offKey]);
  const statusOf = (d) =>
    liveStatus(d.status, { date: d.local_date, today: todayIso, lastOut: d.last_out, firstIn: d.first_in }) ?? d.status;
  const s = all.data?.summary;
  const pick = (v) => setType((t) => (t === v ? null : v));
  const rows = type ? (typed.data?.days ?? []) : days;
  const sel = selected ? byDate.get(selected) : null;

  const fix = (d) =>
    setFixing({
      date: d.local_date,
      line: { inTime: hhmm(d.first_in), outTime: hhmm(d.last_out) },
    });
  const download = async () => {
    setDownloading(true);
    try {
      await attApi.checkCsv({ ...range, ...(type ? { type } : {}) }, `attendance-${bounds.startAd}-${type ?? 'all'}.csv`);
    } catch (e) {
      toast.err(e);
    } finally {
      setDownloading(false);
    }
  };
  const actions = (d) => (
    <Group gap={4} wrap="nowrap" justify="flex-end">
      <Tooltip label="Fix time">
        <ActionIcon variant="default" onClick={() => fix(d)} aria-label={`Fix the time on ${fmtDateLong(d.local_date)}`}>
          <IconClockEdit size={16} stroke={1.6} />
        </ActionIcon>
      </Tooltip>
      {hasRole('hr') ? (
        <Tooltip label="Apply leave">
          <ActionIcon variant="default" onClick={() => setLeaveOn(d.local_date)} aria-label={`Apply leave on ${fmtDateLong(d.local_date)}`}>
            <IconCalendarPlus size={16} stroke={1.6} />
          </ActionIcon>
        </Tooltip>
      ) : null}
    </Group>
  );

  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="wrap" gap="sm">
        <Group gap={6} wrap="nowrap">
          <ActionIcon variant="default" size="lg" aria-label="Previous month" onClick={() => setYm(prevMonth(ym.year, ym.month))}>
            <IconChevronLeft size={16} stroke={1.6} />
          </ActionIcon>
          <Text fw={700} size="sm" w={130} ta="center">
            {bsMonthLabel(ym.year, ym.month)}
          </Text>
          <ActionIcon variant="default" size="lg" aria-label="Next month" onClick={() => setYm(nextMonth(ym.year, ym.month))}>
            <IconChevronRight size={16} stroke={1.6} />
          </ActionIcon>
        </Group>
        <Group gap="xs" wrap="wrap">
          <Select
            value={type}
            onChange={setType}
            data={TYPES.map(({ value, label }) => ({ value, label }))}
            placeholder="All days"
            clearable
            aria-label="Type of day"
            w={170}
          />
          <SegmentedControl
            value={view}
            onChange={setView}
            data={[
              { value: 'calendar', label: 'Calendar' },
              { value: 'list', label: 'List' },
            ]}
          />
          <Tooltip label="Download these days (CSV)">
            <ActionIcon variant="default" size={36} onClick={download} loading={downloading} aria-label="Download these days as CSV">
              <IconFileDownload size={18} stroke={1.6} />
            </ActionIcon>
          </Tooltip>
        </Group>
      </Group>

      <StatStrip
        label={bsMonthLabel(ym.year, ym.month)}
        minWidth={120}
        stats={[
          { key: 'total', label: 'Total days', value: s?.total ?? 0, onClick: () => setType(null), active: !type },
          ...TYPES.map((t) => ({
            key: t.value,
            label: t.label,
            value: s?.[t.count] ?? 0,
            onClick: () => pick(t.value),
            active: type === t.value,
          })),
        ]}
      />

      {view === 'calendar' ? (
        <AttendanceCalendar
          grid={grid}
          byDate={byDate}
          holidays={holidays}
          offByDate={offByDate}
          selected={selected}
          onSelect={setSelected}
          show={!!type}
          highlighted={(ad) => picked.has(ad)}
          statusOf={statusOf}
          todayIso={todayIso}
        />
      ) : (
        <DataTable
          rows={rows}
          rowKey={(d) => d.local_date}
          loading={all.loading || (!!type && typed.loading)}
          error={all.error ?? typed.error}
          onRetry={all.reload}
          emptyTitle={type ? `No ${TYPES.find((t) => t.value === type)?.label.toLowerCase()} this month` : 'No attendance this month'}
          emptyHint="Days appear once they are calculated."
          minWidth={1100}
          columns={[
            {
              key: 'date',
              header: 'Date',
              nowrap: true,
              render: (d) => (
                <>
                  <Text size="sm" className="num">
                    {bsIso(d.local_date)}
                  </Text>
                  <Text size="xs" c="dimmed" className="num">
                    {d.local_date}
                  </Text>
                </>
              ),
            },
            { key: 'type', header: 'Day type', render: (d) => <Text size="sm">{d.day_type}</Text> },
            {
              key: 'shift',
              header: 'Shift',
              render: (d) =>
                d.shift_name ? (
                  <>
                    <Text size="sm">{d.shift_name}</Text>
                    <Text size="xs" c="dimmed" className="num">
                      {d.shift_start}–{d.shift_end}
                    </Text>
                  </>
                ) : (
                  '-'
                ),
            },
            { key: 'status', header: 'Att. status', render: (d) => <Text size="sm">{statusLabel(statusOf(d))}</Text> },
            { key: 'event', header: 'Event', render: (d) => <Text size="sm">{d.event ?? '-'}</Text> },
            { key: 'state', header: 'Att. state', render: (d) => <Text size="sm">{dayState(d, statusOf(d)) || '-'}</Text> },
            { key: 'in', header: 'Check in', nowrap: true, render: (d) => <span className="num">{hhmm(d.first_in) || '-'}</span> },
            { key: 'out', header: 'Check out', nowrap: true, render: (d) => <span className="num">{hhmm(d.last_out) || '-'}</span> },
            {
              key: 'hours',
              header: 'Work hours',
              nowrap: true,
              render: (d) => <span className="num">{d.worked_min ? minutesToHm(d.worked_min) : '-'}</span>,
            },
            {
              key: 'notes',
              header: 'Notes',
              render: (d) => (
                <Text size="xs" c="dimmed">
                  {[d.in_note && `In: ${d.in_note}`, d.out_note && `Out: ${d.out_note}`].filter(Boolean).join(' · ') || '-'}
                </Text>
              ),
            },
            { key: 'act', header: '', label: 'Actions', align: 'right', render: actions },
          ]}
        />
      )}

      <Modal opened={!!sel} onClose={() => setSelected(null)} title={selected ? fmtDateLong(selected) : ''} centered>
        {sel ? (
          <Stack gap="sm">
            <Paper withBorder p="sm" radius="md">
              <Stack gap={4}>
                <Text size="sm">
                  {statusLabel(statusOf(sel))}
                  {sel.event ? ` · ${sel.event}` : ''}
                </Text>
                <Text size="sm" c="dimmed" className="num">
                  {sel.shift_name ? `${sel.shift_name} ${sel.shift_start}–${sel.shift_end} · ` : ''}
                  Check in {hhmm(sel.first_in) || '-'} · Check out {hhmm(sel.last_out) || '-'}
                  {sel.worked_min ? ` · ${minutesToHm(sel.worked_min)} worked` : ''}
                </Text>
                {dayState(sel, statusOf(sel)) ? <Text size="sm">{dayState(sel, statusOf(sel))}</Text> : null}
              </Stack>
            </Paper>
            <Group justify="flex-end">
              {hasRole('hr') ? (
                <Button
                  variant="default"
                  onClick={() => {
                    setLeaveOn(sel.local_date);
                    setSelected(null);
                  }}
                >
                  Apply leave
                </Button>
              ) : null}
              <Button
                onClick={() => {
                  fix(sel);
                  setSelected(null);
                }}
              >
                Fix time
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>

      <Modal opened={!!fixing} onClose={() => setFixing(null)} title="Fix time" size="lg">
        {fixing ? (
          <AssignTimeForm
            initialEmployeeId={employeeId}
            initialDate={fixing.date}
            initialLine={fixing.line}
            onCancel={() => setFixing(null)}
            onDone={async () => {
              setFixing(null);
              await Promise.all([all.reload(), type ? typed.reload() : null]);
            }}
          />
        ) : null}
      </Modal>

      <Modal opened={!!leaveOn} onClose={() => setLeaveOn(null)} title="Apply leave" size="lg">
        {leaveOn ? (
          <LeaveApplyForm
            employeeId={employeeId}
            initialDate={leaveOn}
            submitLabel="Assign leave"
            assign
            onCancel={() => setLeaveOn(null)}
            onDone={async () => {
              setLeaveOn(null);
              await all.reload();
            }}
          />
        ) : null}
      </Modal>
    </Stack>
  );
}
