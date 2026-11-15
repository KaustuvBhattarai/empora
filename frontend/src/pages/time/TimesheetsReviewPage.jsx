import { ActionIcon, Alert, Badge, Button, Drawer, Group, SegmentedControl, Select, Stack, Text, Textarea } from '@mantine/core';
import { IconChevronLeft, IconChevronRight, IconDownload } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { workflow as wfApi } from '../../api';
import { time as timeApi, hhmmOf, weekStartOf } from '../../api/time';
import { useAuth } from '../../auth/AuthProvider';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { SectionTitle } from '../../components/PageHeader';
import { addDays, fmtDateShort, fmtMoney, minutesToHm, relativeTime, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { TimesheetBadge, WeekDays } from './parts';

const weekLabel = (ws) => `${fmtDateShort(ws)} to ${fmtDateShort(addDays(ws, 6))}`;
const isDate = (v) => /^\d{4}-\d{2}-\d{2}$/.test(v ?? '');
const VIEWS = ['approve', 'week', 'history', 'report'];
const GROUPS = ['project', 'client', 'employee', 'activity', 'day'];
const STATUSES = ['submitted', 'approved', 'rejected', 'cancelled'];
const isSubmitted = (p) => p.status === 'submitted' || p.status === 'approved';

/** Logged minus attended, coloured when it is more than an hour off. */
function Diff({ min }) {
  const off = Math.abs(min) > 60;
  return (
    <Text size="sm" ff="monospace" c={off ? 'orange.7' : 'dimmed'}>
      {min > 0 ? '+' : min < 0 ? '−' : ''}
      {hhmmOf(Math.abs(min))}
    </Text>
  );
}

/** One submitted week with its days, and approve or return when it is waiting. */
function ReviewDrawer({ id, onClose, onDecided }) {
  const q = useQuery(() => (id ? timeApi.timesheet(id) : Promise.resolve(null)), [id]);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(null);
  const [checkOnly, setCheckOnly] = useState(false);
  useEffect(() => setCheckOnly(false), [id]);
  const d = q.data;
  const sub = d?.submission;
  const decide = async (kind) => {
    if (!sub?.workflow_instance_id) return;
    if (kind === 'reject' && !reason.trim()) {
      toast.info('Say what needs fixing so they can correct it.');
      return;
    }
    setBusy(kind);
    try {
      if (kind === 'approve') await wfApi.approve(sub.workflow_instance_id, reason.trim() ? { reason: reason.trim() } : undefined);
      else await wfApi.reject(sub.workflow_instance_id, reason.trim());
      toast.ok(kind === 'approve' ? 'Timesheet approved' : 'Timesheet returned');
      setReason('');
      onDecided();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(null);
    }
  };
  return (
    <Drawer
      opened={!!id}
      onClose={onClose}
      position="right"
      size="lg"
      title={d ? `${d.employee.name} · ${weekLabel(d.weekStart)}` : 'Timesheet'}
    >
      {d && sub ? (
        <Stack gap="md">
          <Group gap="xs">
            <TimesheetBadge status={sub.status} />
            <Text size="sm" c="dimmed">
              Sent {relativeTime(sub.submitted_at)}
            </Text>
          </Group>
          <StatStrip
            stats={[
              {
                key: 'logged',
                label: 'Logged',
                value: minutesToHm(d.totals.roundedMin),
                help: 'Project time logged this week, after rounding.',
              },
              {
                key: 'attended',
                label: 'Attended',
                value: minutesToHm(d.totals.attendanceMin),
                help: 'Time worked in attendance on the same days.',
              },
              { key: 'billable', label: 'Billable', value: minutesToHm(d.totals.billableMin), help: 'Logged time on billable entries.' },
              {
                key: 'flags',
                label: 'Days to check',
                value: d.totals.flaggedDays,
                help: 'Days where logged time and attendance disagree, or time was logged with no attendance. Highlights them below.',
                ...(d.totals.flaggedDays ? { onClick: () => setCheckOnly((v) => !v), active: checkOnly, tone: 'warn' } : {}),
              },
            ]}
          />
          {sub.note ? (
            <Alert variant="light" color="gray" title="Note">
              {sub.note}
            </Alert>
          ) : null}
          {sub.decision_comment ? (
            <Alert variant="light" color={sub.status === 'rejected' ? 'red' : 'teal'} title={`${sub.decided_by_name ?? 'Reviewer'}`}>
              {sub.decision_comment}
            </Alert>
          ) : null}
          <WeekDays days={d.days} highlightFlagged={checkOnly} />
          {sub.status === 'submitted' && sub.workflow_instance_id ? (
            <Stack gap="xs">
              <Textarea
                label="Comment"
                description="Required when you return the week."
                value={reason}
                onChange={(e) => setReason(e.currentTarget.value)}
                maxLength={500}
                autosize
                minRows={2}
              />
              <Group justify="flex-end">
                <Button variant="default" color="red" loading={busy === 'reject'} onClick={() => decide('reject')}>
                  Return
                </Button>
                <Button loading={busy === 'approve'} onClick={() => decide('approve')}>
                  Approve
                </Button>
              </Group>
            </Stack>
          ) : null}
        </Stack>
      ) : (
        <Text c="dimmed" size="sm">
          {q.error ?? 'Loading…'}
        </Text>
      )}
    </Drawer>
  );
}

function ToApprove({ onOpen, version }) {
  const q = useQuery(() => timeApi.timesheets({ status: 'submitted' }), [version]);
  return (
    <DataTable
      rows={q.data?.timesheets ?? []}
      rowKey={(r) => r.id}
      loading={q.loading}
      error={q.error}
      onRowClick={(r) => onOpen(r.id)}
      emptyTitle="Nothing waiting"
      emptyHint="Submitted timesheets from your team appear here for approval."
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
                {r.emp_code}
              </Text>
            </div>
          ),
        },
        { key: 'week', header: 'Week', render: (r) => <Text size="sm">{weekLabel(r.week_start)}</Text> },
        {
          key: 'logged',
          header: 'Logged',
          align: 'right',
          render: (r) => (
            <Text size="sm" ff="monospace">
              {hhmmOf(r.total_min)}
            </Text>
          ),
        },
        {
          key: 'att',
          header: 'Attended',
          align: 'right',
          render: (r) => (
            <Text size="sm" ff="monospace" c="dimmed">
              {hhmmOf(r.attendance_min)}
            </Text>
          ),
        },
        { key: 'diff', header: 'Difference', align: 'right', render: (r) => <Diff min={r.diff_min} /> },
        {
          key: 'sent',
          header: 'Sent',
          render: (r) => (
            <Text size="sm" c="dimmed">
              {relativeTime(r.submitted_at)}
            </Text>
          ),
        },
      ]}
    />
  );
}

/** Who has submitted a week. URL filters: `week` (its first day; default this week) and `show` = sub|missing. */
function TeamWeek({ onOpen }) {
  const thisWeek = weekStartOf(todayNpt());
  const [f, setF] = useUrlFilters({ week: '', show: '' });
  const week = isDate(f.week) ? weekStartOf(f.week) : thisWeek;
  const setWeek = (w) => setF({ week: w === thisWeek ? '' : w });
  const show = f.show === 'sub' || f.show === 'missing' ? f.show : '';
  const q = useQuery(() => timeApi.teamWeek(week), [week]);
  const people = q.data?.people ?? [];
  const submitted = people.filter(isSubmitted).length;
  const shown = show === 'sub' ? people.filter(isSubmitted) : show === 'missing' ? people.filter((p) => !isSubmitted(p)) : people;
  const pick = (key) => ({ onClick: () => setF({ show: show === key ? '' : key }), active: show === key });
  return (
    <Stack gap="md">
      <SectionTitle
        hint={weekLabel(week)}
        actions={
          <Group gap="xs">
            <ActionIcon variant="default" size="lg" aria-label="Previous week" onClick={() => setWeek(addDays(week, -7))}>
              <IconChevronLeft size={16} />
            </ActionIcon>
            <Button variant="default" size="sm" disabled={week === thisWeek} onClick={() => setWeek(thisWeek)}>
              This week
            </Button>
            <ActionIcon
              variant="default"
              size="lg"
              aria-label="Next week"
              disabled={week >= thisWeek}
              onClick={() => setWeek(addDays(week, 7))}
            >
              <IconChevronRight size={16} />
            </ActionIcon>
          </Group>
        }
      >
        Who has submitted
      </SectionTitle>
      <StatStrip
        stats={[
          {
            key: 'people',
            label: 'People',
            value: people.length,
            help: 'People whose timesheets you review. Shows everyone.',
            onClick: () => setF({ show: '' }),
          },
          {
            key: 'sub',
            label: 'Submitted',
            value: submitted,
            help: "This week's timesheets sent for approval or already approved.",
            ...pick('sub'),
          },
          {
            key: 'missing',
            label: 'Not submitted',
            value: people.length - submitted,
            help: "People who have not sent this week's timesheet, or whose timesheet was returned or withdrawn.",
            ...pick('missing'),
            ...(people.length - submitted > 0 ? { tone: 'warn' } : {}),
          },
          {
            key: 'hours',
            label: 'Logged',
            value: minutesToHm(people.reduce((s, p) => s + p.tracked_min, 0)),
            help: 'Project time everyone logged this week.',
          },
        ]}
      />
      <DataTable
        rows={shown}
        rowKey={(r) => r.employee_id}
        loading={q.loading}
        error={q.error}
        onRowClick={(r) => {
          if (r.timesheet_id) onOpen(r.timesheet_id);
        }}
        emptyTitle="No one to show"
        emptyHint="People who report to you appear here."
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
                  {r.emp_code}
                </Text>
              </div>
            ),
          },
          {
            key: 'logged',
            header: 'Logged',
            align: 'right',
            render: (r) => (
              <Text size="sm" ff="monospace">
                {hhmmOf(r.tracked_min)}
              </Text>
            ),
          },
          {
            key: 'att',
            header: 'Attended',
            align: 'right',
            render: (r) => (
              <Text size="sm" ff="monospace" c="dimmed">
                {hhmmOf(r.attendance_min)}
              </Text>
            ),
          },
          { key: 'diff', header: 'Difference', align: 'right', render: (r) => <Diff min={r.tracked_min - r.attendance_min} /> },
          { key: 'status', header: 'Timesheet', render: (r) => <TimesheetBadge status={r.status} /> },
        ]}
      />
    </Stack>
  );
}

/** Every timesheet. URL filter: `status` = submitted|approved|rejected|cancelled. */
function History({ onOpen, version }) {
  const [f, setF] = useUrlFilters({ status: '' });
  const status = STATUSES.includes(f.status) ? f.status : null;
  const setStatus = (v) => setF({ status: v ?? '' });
  const q = useQuery(() => timeApi.timesheets(status ? { status } : undefined), [status, version]);
  return (
    <Stack gap="md">
      <Group justify="flex-end">
        <Select
          size="xs"
          w={200}
          placeholder="Every status"
          clearable
          value={status}
          onChange={setStatus}
          data={[
            { value: 'submitted', label: 'Waiting for approval' },
            { value: 'approved', label: 'Approved' },
            { value: 'rejected', label: 'Returned' },
            { value: 'cancelled', label: 'Withdrawn' },
          ]}
        />
      </Group>
      <DataTable
        rows={q.data?.timesheets ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRowClick={(r) => onOpen(r.id)}
        emptyTitle="No timesheets yet"
        emptyHint="Timesheets appear here once people submit their weeks."
        columns={[
          {
            key: 'name',
            header: 'Employee',
            render: (r) => (
              <Text size="sm" fw={500}>
                {r.name_en}
              </Text>
            ),
          },
          { key: 'week', header: 'Week', render: (r) => <Text size="sm">{weekLabel(r.week_start)}</Text> },
          {
            key: 'logged',
            header: 'Logged',
            align: 'right',
            render: (r) => (
              <Text size="sm" ff="monospace">
                {hhmmOf(r.total_min)}
              </Text>
            ),
          },
          { key: 'diff', header: 'vs attended', align: 'right', render: (r) => <Diff min={r.diff_min} /> },
          { key: 'status', header: 'Status', render: (r) => <TimesheetBadge status={r.status} /> },
          {
            key: 'by',
            header: 'Decided by',
            render: (r) => (
              <Text size="sm" c="dimmed">
                {r.decided_by_name ?? '—'}
              </Text>
            ),
          },
        ]}
      />
    </Stack>
  );
}

/**
 * Hours by project, client, person, activity or day, with billable value and budget use; downloadable. URL filters:
 * `from` and `to` (default the last 30 days) and `groupBy` = project|client|employee|activity|day.
 */
export function HoursReport() {
  const [uf, setUf] = useUrlFilters({ from: '', to: '', groupBy: 'project' });
  const from = isDate(uf.from) ? uf.from : addDays(todayNpt(), -29);
  const to = isDate(uf.to) ? uf.to : todayNpt();
  const groupBy = GROUPS.includes(uf.groupBy) ? uf.groupBy : 'project';
  const setFrom = (v) => setUf({ from: v ?? '' });
  const setTo = (v) => setUf({ to: v ?? '' });
  const setGroupBy = (v) => setUf({ groupBy: v });
  const f = from ?? todayNpt();
  const t = to ?? todayNpt();
  const q = useQuery(() => timeApi.summary({ from: f, to: t, groupBy }), [f, t, groupBy]);
  const rows = q.data?.rows ?? [];
  const label = groupBy === 'day' ? (r) => fmtDateShort(r.label) : (r) => r.label;
  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-end" wrap="wrap" gap="sm">
        <Group gap="sm" align="flex-end" wrap="wrap">
          <DateField label="From" value={from} onChange={setFrom} maxDate={to ?? todayNpt()} w={180} />
          <DateField label="To" value={to} onChange={setTo} maxDate={todayNpt()} w={180} />
          <SegmentedControl
            value={groupBy}
            onChange={(v) => setGroupBy(v)}
            data={[
              { value: 'project', label: 'Project' },
              { value: 'client', label: 'Client' },
              { value: 'employee', label: 'Person' },
              { value: 'activity', label: 'Activity' },
              { value: 'day', label: 'Day' },
            ]}
          />
        </Group>
        <Group gap="xs">
          <Button
            variant="default"
            size="sm"
            leftSection={<IconDownload size={16} stroke={1.6} />}
            onClick={() => timeApi.downloadSummary({ from: f, to: t, groupBy }).catch((e) => toast.err(e, 'Download failed'))}
          >
            Summary CSV
          </Button>
          <Button
            variant="default"
            size="sm"
            leftSection={<IconDownload size={16} stroke={1.6} />}
            onClick={() => timeApi.downloadEntries({ from: f, to: t }).catch((e) => toast.err(e, 'Download failed'))}
          >
            All entries CSV
          </Button>
        </Group>
      </Group>
      <StatStrip
        stats={[
          {
            key: 'hours',
            label: 'Hours',
            value: q.data ? q.data.totals.hours.toFixed(2) : '—',
            help: 'All hours logged in this period; the table below breaks them down.',
          },
          {
            key: 'billable',
            label: 'Billable hours',
            value: q.data ? q.data.totals.billableHours.toFixed(2) : '—',
            help: 'Hours on billable entries.',
          },
          {
            key: 'amount',
            label: 'Billable amount',
            value: q.data ? fmtMoney(q.data.totals.billableAmount) : '—',
            help: 'The value of the billable hours at their billing rates.',
          },
        ]}
      />
      {q.data?.rounding.step ? (
        <Text size="xs" c="dimmed">
          Each entry is rounded {q.data.rounding.mode} to {q.data.rounding.step} minutes.
        </Text>
      ) : null}
      <DataTable
        rows={rows}
        rowKey={(r) => r.key}
        loading={q.loading}
        error={q.error}
        emptyTitle="No time in this range"
        emptyHint="Pick a longer range or check that people are logging time."
        columns={[
          {
            key: 'label',
            header: groupBy === 'employee' ? 'Person' : groupBy[0].toUpperCase() + groupBy.slice(1),
            render: (r) => (
              <Group gap={6} wrap="nowrap">
                <Text size="sm" fw={500}>
                  {label(r)}
                </Text>
                {r.code ? (
                  <Text size="xs" c="dimmed" ff="monospace">
                    {r.code}
                  </Text>
                ) : null}
              </Group>
            ),
          },
          {
            key: 'hours',
            header: 'Hours',
            align: 'right',
            render: (r) => (
              <Text size="sm" ff="monospace">
                {r.hours.toFixed(2)}
              </Text>
            ),
          },
          {
            key: 'billable',
            header: 'Billable',
            align: 'right',
            render: (r) => (
              <Text size="sm" ff="monospace">
                {r.billable_hours.toFixed(2)}
              </Text>
            ),
          },
          {
            key: 'amount',
            header: 'Amount',
            align: 'right',
            render: (r) => <Text size="sm">{r.billable_amount ? fmtMoney(r.billable_amount) : '—'}</Text>,
          },
          ...(groupBy === 'project'
            ? [
                {
                  key: 'budget',
                  header: 'Budget used',
                  align: 'right',
                  render: (r) =>
                    r.budget_used_pct === null ? (
                      <Text size="sm" c="dimmed">
                        —
                      </Text>
                    ) : (
                      <Badge variant="light" color={r.budget_used_pct >= 100 ? 'red' : r.budget_used_pct >= 80 ? 'orange' : 'teal'}>
                        {r.budget_used_pct}% of {r.budget_hours} h
                      </Badge>
                    ),
                },
              ]
            : []),
        ]}
      />
    </Stack>
  );
}

/** Managers review their team's timesheets; HR sees everyone. URL filter: `view` = approve|week|history|report. */
export default function TimesheetsReviewPage() {
  const { hasRole } = useAuth();
  const [f, setF] = useUrlFilters({ view: 'approve' });
  const view = VIEWS.includes(f.view) ? f.view : 'approve';
  const setView = (v) => setF({ view: v });
  const [open, setOpen] = useState(null);
  const [version, setVersion] = useState(0);
  return (
    <Stack gap="lg">
      <SectionTitle
        hint={
          hasRole('hr')
            ? "Everyone's project time, compared with their attendance."
            : "Your team's project time, compared with their attendance."
        }
        actions={
          <SegmentedControl
            size="xs"
            value={view}
            onChange={(v) => setView(v)}
            data={[
              { value: 'approve', label: 'To approve' },
              { value: 'week', label: 'This week' },
              { value: 'history', label: 'History' },
              { value: 'report', label: 'Hours report' },
            ]}
          />
        }
      >
        Timesheets
      </SectionTitle>
      {view === 'approve' ? <ToApprove onOpen={setOpen} version={version} /> : null}
      {view === 'week' ? <TeamWeek onOpen={setOpen} /> : null}
      {view === 'history' ? <History onOpen={setOpen} version={version} /> : null}
      {view === 'report' ? <HoursReport /> : null}
      <ReviewDrawer id={open} onClose={() => setOpen(null)} onDecided={() => setVersion((v) => v + 1)} />
    </Stack>
  );
}
