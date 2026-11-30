import { Avatar, Badge, Group, SegmentedControl, Stack, Text } from '@mantine/core';
import { useEffect, useState } from 'react';
import { attendance as attApi, punch as punchApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { liveStatus, StatusBadge } from '../../components/StatusBadge';
import { fmtDateLong, fmtTime, minutesToHm, todayNpt } from '../../lib/format';
import { pollAllowed } from '../../lib/session';
import { useQuery } from '../../lib/useQuery';
import { onTravel } from '../../lib/travel';
import { useUrlFilters } from '../../lib/useUrlFilters';

const notYetIn = (r) => !r.first_in && r.status !== 'Holiday' && r.status !== 'WeeklyOff' && r.status !== 'OnLeave' && !onTravel(r);
const onLeave = (r) => r.status === 'OnLeave' || r.status === 'HalfDayLeave';
/** One rule per filter, used for both the count on the strip and the rows shown, so the two always agree. */
const MATCH = {
  in: (r) => !!r.first_in,
  late: (r) => (r.late_min ?? 0) > 0,
  absent: (r) => r.status === 'Absent',
  notyet: notYetIn,
  leave: onLeave,
  travel: onTravel,
  remote: (r) => !!r.remote,
};
const REFRESH_MS = 60_000;

/**
 * Who is in on a day. URL filters (links from dashboards and insights): `filter` = all|in|late|absent|notyet|leave|travel|remote
 * and `date` (YYYY-MM-DD, default today). Today's view refreshes every minute while the tab is visible.
 */
export default function TeamTodayPage() {
  const today = todayNpt();
  const [f, setF] = useUrlFilters({ date: today, filter: 'all' });
  const date = f.date || today;
  const filter = MATCH[f.filter] ? f.filter : 'all';
  const setFilter = (v) => setF({ filter: v });
  const q = useQuery(() => attApi.today(date), [date], { enabled: !!date });
  const [updatedAt, setUpdatedAt] = useState(null);
  const isToday = date === today;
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
        .today(date, { background: true })
        .then((d) => q.setData(d))
        .catch(() => {});
    }, REFRESH_MS);
    return () => window.clearInterval(id);
  }, [isToday, date]); // eslint-disable-line react-hooks/exhaustive-deps
  const all = q.data?.rows ?? [];
  const rows = filter === 'all' ? all : all.filter(MATCH[filter]);
  const counts = Object.fromEntries(Object.entries(MATCH).map(([k, m]) => [k, all.filter(m).length]));
  const stat = (key, label, extra = {}) => ({
    key,
    label,
    value: q.loading && !all.length ? '—' : counts[key],
    onClick: () => setFilter(filter === key ? 'all' : key),
    active: filter === key,
    ...extra,
  });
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
      <Group justify="space-between" wrap="wrap" gap="sm">
        <SegmentedControl
          value={filter}
          onChange={setFilter}
          data={[
            { value: 'all', label: 'Everyone' },
            { value: 'in', label: 'In' },
            { value: 'late', label: 'Late' },
            { value: 'absent', label: 'Absent' },
            { value: 'notyet', label: isToday ? 'Not yet in' : 'No punch' },
            { value: 'remote', label: 'From home' },
            { value: 'leave', label: 'On leave' },
            { value: 'travel', label: 'On travel' },
          ]}
        />
        <Text size="sm" c="dimmed">
          {rows.length} {rows.length === 1 ? 'person' : 'people'}
        </Text>
      </Group>
      <DataTable
        rows={rows}
        rowKey={(r) => r.employee_id}
        caption="Team today"
        pageSize={50}
        loading={q.loading}
        error={q.error}
        emptyTitle={filter === 'all' ? 'No one on your team yet' : 'No one matches this filter'}
        emptyHint={filter === 'all' ? 'Employees who report to you will appear here.' : 'Switch to Everyone to see the whole team.'}
        columns={[
          {
            key: 'emp',
            header: 'Name',
            sortValue: (r) => r.name_en,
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
                  <Badge size="xs" variant="light" color="yellow">
                    On {r.on_break} break
                  </Badge>
                ) : null}
              </Group>
            ),
            sticky: true,
          },
          {
            key: 'status',
            header: 'Status',
            sortValue: (r) => r.status ?? (r.first_in ? 'Present' : null),
            render: (r) => (
              <StatusBadge
                status={
                  liveStatus(r.status, { date, today, firstIn: r.first_in, lastOut: r.last_out }) ??
                  (r.first_in ? 'Present' : 'NotComputed')
                }
                late={r.late_min}
                remote={r.remote}
              />
            ),
          },
          {
            key: 'in',
            header: 'First in',
            align: 'right',
            sortValue: (r) => r.first_in,
            render: (r) => <span className="num">{fmtTime(r.first_in)}</span>,
          },
          {
            key: 'out',
            header: 'Last out',
            align: 'right',
            sortValue: (r) => r.last_out,
            render: (r) => <span className="num">{fmtTime(r.last_out)}</span>,
          },
          {
            key: 'breaks',
            header: 'Breaks',
            sortValue: (r) => r.break_min || null,
            align: 'right',
            render: (r) => <span className="num">{r.break_min ? minutesToHm(r.break_min) : '—'}</span>,
          },
          {
            key: 'worked',
            header: 'Worked',
            align: 'right',
            sortValue: (r) => r.worked_min ?? null,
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
        ]}
      />
    </Stack>
  );
}
