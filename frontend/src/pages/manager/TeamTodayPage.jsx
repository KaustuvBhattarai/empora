import { Avatar, Badge, Chip, Group, Select, Stack, Text } from '@mantine/core';
import { useEffect, useState } from 'react';
import { attendance as attApi, punch as punchApi } from '../../api';
import { get } from '../../api/client';
import { useAuth } from '../../auth/AuthProvider';
import { DayDrawer } from '../../components/attendance/DayDrawer';
import { RemovePunch } from '../../components/attendance/RemovePunch';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { liveStatus, StatusBadge, statusLabel } from '../../components/StatusBadge';
import { AREA } from '../../lib/access';
import { applyView, dayTypeName, dayViews, removable, SOURCE_OPTIONS, sourceName } from '../../lib/dailyAttendance';
import { fmtDateLong, fmtTime, minutesToHm, todayNpt } from '../../lib/format';
import { pollAllowed } from '../../lib/session';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const REFRESH_MS = 60_000;
const SERVER_FILTERS = ['branchId', 'orgUnitId', 'employeeId', 'source'];
const mins = (m) => (m ? <span className="num">{m}</span> : '—');
// Shown until someone picks their own columns; RigoHR's 26 columns are all in the chooser.
const HIDDEN_AT_FIRST = [
  'office',
  'daytype',
  'earlyin',
  'lateout',
  'brk_out',
  'brk_in',
  'inplace',
  'outplace',
  'innote',
  'outnote',
  'dept',
  'title',
];

/**
 * Who is in on a day (RigoHR's Daily Attendance). URL filters (links from dashboards and insights): `filter` is a day
 * view (lib/dailyAttendance: in|absent|missing|notyet|leave|travel|late|early_in|late_out|early_out|remote|on_site|off_site),
 * `date` (YYYY-MM-DD, default today), and branchId, orgUnitId, employeeId and source go to the server. A row opens the
 * day: every punch, the replaced ones marked. Today's view refreshes every minute while the tab is visible.
 */
export default function TeamTodayPage() {
  const today = todayNpt();
  const { hasRole, user } = useAuth();
  const [f, setF] = useUrlFilters({ date: today, filter: 'all', branchId: '', orgUnitId: '', employeeId: '', source: '' });
  const date = f.date || today;
  const isToday = date === today;
  const filters = Object.fromEntries(SERVER_FILTERS.map((k) => [k, f[k] || undefined]));
  const filterKey = JSON.stringify(filters);
  const q = useQuery(() => attApi.today(date, undefined, filters), [date, filterKey], { enabled: !!date });
  const [updatedAt, setUpdatedAt] = useState(null);
  const [open, setOpen] = useState(null);
  const [lookups, setLookups] = useState({ branches: [], units: [] });
  const company = hasRole(...AREA.attendance, 'executive');
  // RigoHR's Delete attendance (AT-24): HR removes a wrong punch, never from their own attendance.
  const canRemove = hasRole(...AREA.attendance);
  useEffect(() => {
    if (!company) return;
    get('/people/structure')
      .then((r) =>
        setLookups({
          branches: r.branches.map((b) => ({ value: b.id, label: b.name_en })),
          units: r.units.map((u) => ({ value: u.id, label: u.name_en })),
        }),
      )
      .catch(() => {});
  }, [company]);
  useEffect(() => {
    if (q.data) setUpdatedAt(new Date());
  }, [q.data]);
  useEffect(() => {
    if (!isToday) return undefined;
    // A quiet refresh: the rows stay on screen while the new ones load, and a failed refresh keeps the last ones.
    // It is a background read: it does not keep an unattended session open (UX-002), and it pauses while the tab is
    // hidden or nobody has used the page for a while.
    const id = window.setInterval(() => {
      if (!pollAllowed()) return;
      attApi
        .today(date, { background: true }, filters)
        .then((d) => q.setData(d))
        .catch(() => {});
    }, REFRESH_MS);
    return () => window.clearInterval(id);
  }, [isToday, date, filterKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const all = q.data?.rows ?? [];
  const { counts, rows, key: filter } = applyView(all, f.filter, { isToday });
  const setFilter = (v) => setF({ filter: v });
  const views = dayViews({ isToday });
  const stat = (key, label, extra = {}) => ({
    key,
    label,
    value: q.loading && !all.length ? '—' : counts[key],
    onClick: () => setFilter(filter === key ? 'all' : key),
    active: filter === key,
    ...extra,
  });
  const status = (r) =>
    liveStatus(r.status, { date, today, firstIn: r.first_in, lastOut: r.last_out }) ?? (r.first_in ? 'Present' : 'NotComputed');
  return (
    <Stack gap="lg">
      <PageHeader
        title="Who's in"
        subtitle={`${fmtDateLong(date)}${isToday ? `. Refreshes every minute${updatedAt ? `; updated ${fmtTime(updatedAt)}` : ''}.` : ''}`}
        actions={<DateField value={date} onChange={(v) => setF({ date: v || today })} w={200} />}
      />
      <StatStrip
        label="Who's in"
        stats={[
          stat('in', 'In', {
            tone: 'ok',
            help: 'People with a clock-in on the day.',
            ...(all.length ? { hint: `of ${all.length} on the team` } : {}),
          }),
          stat('late', 'Late', { tone: 'warn', help: 'People who arrived after their shift start and grace time.' }),
          stat('absent', 'Absent', { tone: 'bad', help: 'Working days calculated as absent.' }),
          stat('notyet', isToday ? 'Not yet in' : 'No punch', {
            help: 'No clock-in yet, leaving out holidays, weekly offs and full-day leave.',
          }),
          stat('remote', 'From home', { help: 'Clocked in from home or another approved remote place.' }),
          stat('leave', 'On leave', { help: 'On full-day or half-day leave.' }),
          stat('travel', 'On travel', { help: 'On an approved trip. Travel days count as attendance.' }),
        ]}
      />
      <Group gap="sm" align="flex-end" wrap="wrap">
        <EmployeePicker
          label="Employee"
          placeholder="Everyone"
          value={f.employeeId || null}
          onChange={(v) => setF({ employeeId: v || '' })}
          clearable
          w={{ base: '100%', sm: 240 }}
        />
        {company ? (
          <>
            <Select
              label="Branch"
              placeholder="All branches"
              data={lookups.branches}
              value={f.branchId || null}
              onChange={(v) => setF({ branchId: v || '' })}
              clearable
              searchable
              w={{ base: '100%', sm: 190 }}
            />
            <Select
              label="Department"
              placeholder="All departments"
              data={lookups.units}
              value={f.orgUnitId || null}
              onChange={(v) => setF({ orgUnitId: v || '' })}
              clearable
              searchable
              w={{ base: '100%', sm: 210 }}
            />
          </>
        ) : null}
        <Select
          label="Source"
          placeholder="Any source"
          data={SOURCE_OPTIONS}
          value={f.source || null}
          onChange={(v) => setF({ source: v || '' })}
          clearable
          w={{ base: '100%', sm: 170 }}
        />
      </Group>
      <Chip.Group multiple={false} value={filter} onChange={setFilter}>
        <Group gap="xs" wrap="wrap" role="radiogroup" aria-label="Show one group of people">
          <Chip value="all">
            <span className="hj-chip">
              All <span className="hj-count num">{all.length}</span>
            </span>
          </Chip>
          {views.map((v) => (
            <Chip key={v.key} value={v.key}>
              <span className="hj-chip">
                {v.label} <span className="hj-count num">{counts[v.key] ?? 0}</span>
              </span>
            </Chip>
          ))}
        </Group>
      </Chip.Group>
      <DataTable
        rows={rows}
        rowKey={(r) => r.employee_id}
        caption="Team today"
        pageSize={50}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        columnsId="attendance-today"
        defaultHidden={HIDDEN_AT_FIRST}
        exportCsv={{ filename: `daily-attendance-${date}` }}
        onRowClick={(r) => setOpen(r)}
        rowLabel={(r) => `Open ${r.name_en}'s day`}
        emptyTitle={filter === 'all' ? 'No one on your team yet' : 'No one matches this filter'}
        emptyHint={filter === 'all' ? 'Employees who report to you will appear here.' : 'Choose All to see the whole team.'}
        columns={[
          {
            key: 'emp',
            header: 'Name',
            sortValue: (r) => r.name_en,
            csv: (r) => `${r.name_en} (${r.emp_code})`,
            render: (r) => (
              <Group gap="sm" wrap="nowrap">
                {r.photo_id ? (
                  <Avatar src={punchApi.photoUrl(r.photo_id)} size={30} radius="xl" alt={`${r.name_en} clock-in photo`} />
                ) : null}
                <div>
                  <Text size="sm" fw={500}>
                    {r.name_en}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {r.emp_code}
                    {r.field_place ? ` · at ${r.field_place}` : ''}
                  </Text>
                </div>
                {r.on_break ? (
                  <Badge size="xs" variant="light" color="gray">
                    On {r.on_break} break
                  </Badge>
                ) : null}
              </Group>
            ),
            sticky: true,
          },
          { key: 'dept', header: 'Department', sortValue: (r) => r.department ?? '', render: (r) => r.department ?? '—' },
          { key: 'title', header: 'Job title', sortValue: (r) => r.designation ?? '', render: (r) => r.designation ?? '—' },
          {
            key: 'shift',
            header: 'Shift',
            sortValue: (r) => r.shift_name ?? r.shift_code ?? '',
            render: (r) => r.shift_name ?? r.shift_code ?? '—',
          },
          {
            key: 'office',
            header: 'Office time',
            sortValue: (r) => r.office_time ?? '',
            render: (r) => <span className="num">{r.office_time ?? '—'}</span>,
          },
          { key: 'daytype', header: 'Day type', sortValue: (r) => dayTypeName(r.day_type), render: (r) => dayTypeName(r.day_type) || '—' },
          {
            key: 'status',
            header: 'Status',
            sortValue: (r) => r.status ?? (r.first_in ? 'Present' : null),
            csv: (r) => statusLabel(status(r)),
            render: (r) => <StatusBadge status={status(r)} late={r.late_min} remote={r.remote} />,
          },
          { key: 'event', header: 'Event', sortValue: (r) => r.leave_type ?? '', render: (r) => r.leave_type ?? '—' },
          {
            key: 'in',
            header: 'First in',
            align: 'right',
            sortValue: (r) => r.first_in,
            csv: (r) => fmtTime(r.first_in),
            render: (r) => <span className="num">{fmtTime(r.first_in)}</span>,
          },
          { key: 'insrc', header: 'In source', sortValue: (r) => sourceName(r.in_source), render: (r) => sourceName(r.in_source) || '—' },
          {
            key: 'out',
            header: 'Last out',
            align: 'right',
            sortValue: (r) => r.last_out,
            csv: (r) => fmtTime(r.last_out),
            render: (r) => <span className="num">{fmtTime(r.last_out)}</span>,
          },
          {
            key: 'outsrc',
            header: 'Out source',
            sortValue: (r) => sourceName(r.out_source),
            render: (r) => sourceName(r.out_source) || '—',
          },
          { key: 'latein', header: 'Late in (min)', align: 'right', sortValue: (r) => r.late_min || 0, render: (r) => mins(r.late_min) },
          {
            key: 'earlyin',
            header: 'Early in (min)',
            align: 'right',
            sortValue: (r) => r.early_in_min || 0,
            render: (r) => mins(r.early_in_min),
          },
          {
            key: 'lateout',
            header: 'Late out (min)',
            align: 'right',
            sortValue: (r) => r.late_out_min || 0,
            render: (r) => mins(r.late_out_min),
          },
          {
            key: 'earlyout',
            header: 'Early out (min)',
            align: 'right',
            sortValue: (r) => r.early_min || 0,
            render: (r) => mins(r.early_min),
          },
          {
            key: 'brk_out',
            header: 'Break out',
            align: 'right',
            sortValue: (r) => r.break_out ?? '',
            csv: (r) => fmtTime(r.break_out),
            render: (r) => <span className="num">{fmtTime(r.break_out)}</span>,
          },
          {
            key: 'brk_in',
            header: 'Break in',
            align: 'right',
            sortValue: (r) => r.break_in ?? '',
            csv: (r) => fmtTime(r.break_in),
            render: (r) => <span className="num">{fmtTime(r.break_in)}</span>,
          },
          {
            key: 'breaks',
            header: 'Breaks',
            sortValue: (r) => r.break_min || null,
            csv: (r) => (r.break_min ? minutesToHm(r.break_min) : ''),
            align: 'right',
            render: (r) => <span className="num">{r.break_min ? minutesToHm(r.break_min) : '—'}</span>,
          },
          {
            key: 'worked',
            header: 'Worked',
            align: 'right',
            sortValue: (r) => r.worked_min ?? null,
            csv: (r) => minutesToHm(r.worked_min),
            sortFirst: 'desc',
            render: (r) => (
              <span className="num">
                {r.first_in && !r.last_out && isToday ? (
                  <>
                    {minutesToHm(Math.max(0, Math.round((Date.now() - Date.parse(r.first_in)) / 60_000)))}
                    <Text span size="xs" c="dimmed">
                      {' '}
                      so far
                    </Text>
                  </>
                ) : (
                  minutesToHm(r.worked_min)
                )}
              </span>
            ),
          },
          { key: 'branch', header: 'Branch', sortValue: (r) => r.branch ?? '', render: (r) => r.branch ?? '—' },
          {
            key: 'inplace',
            header: 'In location/IP',
            sortValue: (r) => r.in_place ?? '',
            render: (r) => (r.in_place ?? '—') + (r.off_site ? ' · off site' : ''),
          },
          { key: 'outplace', header: 'Out location/IP', sortValue: (r) => r.out_place ?? '', render: (r) => r.out_place ?? '—' },
          { key: 'innote', header: 'In note', sortValue: (r) => r.in_note ?? '', render: (r) => r.in_note ?? '—' },
          { key: 'outnote', header: 'Out note', sortValue: (r) => r.out_note ?? '', render: (r) => r.out_note ?? '—' },
        ]}
      />
      {open ? (
        <DayDrawer
          opened
          onClose={() => setOpen(null)}
          person={{ id: open.employee_id, name: open.name_en, code: open.emp_code }}
          date={date}
          status={status(open)}
          actions={
            canRemove && open.employee_id !== user?.employeeId
              ? (p, reload) =>
                  removable(p) ? (
                    <RemovePunch
                      punch={p}
                      onDone={() => {
                        reload();
                        q.reload();
                      }}
                    />
                  ) : null
              : undefined
          }
        />
      ) : null}
    </Stack>
  );
}
