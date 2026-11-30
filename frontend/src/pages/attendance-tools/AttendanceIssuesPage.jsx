import { Badge, Button, Group, SegmentedControl, Stack, Text, Tooltip } from '@mantine/core';
import { IconBell } from '@tabler/icons-react';
import { adToBs, bsMonthBounds } from '@/lib/bs-calendar';
import { useState } from 'react';
import { attendanceTools } from '../../api/attendanceTools';
import { BsMonthPicker } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { SectionTitle } from '../../components/PageHeader';
import { addDays, bsMonthLabel, fmtDateShort, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { IssueFilters, RemindAll, issueQuery } from './IssueFilters';

const list = (dates) => dates.map(fmtDateShort).join(', ');
const dayCount = (n) => `${n} ${n === 1 ? 'day' : 'days'}`;

// The people behind each number on the strip.
const SHOW = {
  missing: (r) => r.missing.length > 0,
  absent: (r) => r.absent.length > 0,
  pending: (r) => r.pending.length > 0,
};

/**
 * Attendance issues before payroll: missing punches, absences nobody has asked to cover, and leave and time requests still
 * waiting. One click reminds the employee or the approver (at most once a day each). Managers see their team, HR everyone.
 * URL filters: `mode` = month|recent, `month` = the BS month as YYYY-MM (default the current month) and `show` =
 * missing|absent|pending, set by the numbers on the strip, and Rigo's filters `branch`, `department`, `level`, `category` and
 * `employee`. "Remind all" reminds everyone in the list shown (at most once a day each).
 */
export default function AttendanceIssuesPage() {
  const now = adToBs(todayNpt());
  const [f, setF] = useUrlFilters({
    mode: 'month',
    month: '',
    show: '',
    branch: '',
    department: '',
    level: '',
    category: '',
    employee: '',
  });
  const mode = f.mode === 'recent' ? 'recent' : 'month';
  const m = /^(\d{4})-(\d{2})$/.exec(f.month);
  const month =
    m && Number(m[2]) >= 1 && Number(m[2]) <= 12 ? { year: Number(m[1]), month: Number(m[2]) } : { year: now.year, month: now.month };
  const setMonth = (v) =>
    setF({ month: v.year === now.year && v.month === now.month ? '' : `${v.year}-${String(v.month).padStart(2, '0')}` });
  const show = SHOW[f.show] ? f.show : '';
  const bounds = bsMonthBounds(month.year, month.month);
  const from = mode === 'month' ? bounds.startAd : addDays(todayNpt(), -13);
  const to = mode === 'month' ? bounds.endAd : todayNpt();
  const filters = issueQuery(f);
  const q = useQuery(() => attendanceTools.issues(from, to, filters), [from, to, f.branch, f.department, f.level, f.category, f.employee]);
  const [busy, setBusy] = useState(null);
  const all = q.data?.rows ?? [];
  const rows = show ? all.filter(SHOW[show]) : all;
  const s = q.data?.summary;
  const pick = (key) => ({ onClick: () => setF({ show: show === key ? '' : key }), active: show === key });

  const nudge = async (key, fn) => {
    setBusy(key);
    try {
      const r = await fn();
      if (r.already) toast.info('Already reminded today.');
      else toast.ok(r.sent === 1 ? 'Reminder sent.' : `${r.sent} reminders sent.`);
    } catch (e) {
      toast.err(e, 'Reminder not sent');
    } finally {
      setBusy(null);
    }
  };
  const pending = (p) => (
    <Group key={p.instanceId} gap={6} wrap="nowrap">
      <Badge size="sm" variant="light" color={p.type === 'leave' ? 'blue' : 'orange'}>
        {p.label}
      </Badge>
      <Text size="xs" c="dimmed">
        {p.from === p.to ? fmtDateShort(p.from) : `${fmtDateShort(p.from)} to ${fmtDateShort(p.to)}`}, step {p.step} of {p.steps}, waiting{' '}
        {dayCount(p.ageDays)} on {p.waitingOn.map((w) => w.name).join(', ') || 'nobody'}
      </Text>
      <Tooltip label="Remind the approver">
        <Button
          size="compact-xs"
          variant="subtle"
          aria-label={`Remind ${p.waitingOn.map((w) => w.name).join(', ') || 'the approver'}`}
          loading={busy === p.instanceId}
          onClick={() => void nudge(p.instanceId, () => attendanceTools.nudgeApprover(p.instanceId))}
        >
          <IconBell size={13} stroke={1.6} />
        </Button>
      </Tooltip>
    </Group>
  );

  return (
    <Stack gap="lg">
      <SectionTitle
        hint="Fix these before payroll: a missing punch is paid as worked, an absence with no leave or time request is unpaid, and waiting requests do not count until approved."
        actions={
          <Group gap="xs" align="flex-end">
            <SegmentedControl
              size="xs"
              value={mode}
              onChange={(v) => setF({ mode: v })}
              data={[
                { value: 'month', label: 'Month' },
                { value: 'recent', label: 'Last 14 days' },
              ]}
            />
            {mode === 'month' ? <BsMonthPicker value={month} onChange={setMonth} /> : null}
          </Group>
        }
      >
        Attendance issues{mode === 'month' ? `, ${bsMonthLabel(month.year, month.month)}` : ''}
      </SectionTitle>
      <IssueFilters value={f} onChange={setF} />
      <StatStrip
        stats={[
          {
            key: 'people',
            label: 'People with issues',
            value: s?.employees ?? 0,
            help: 'People with at least one missing punch, unexplained absence or waiting request. Shows everyone.',
            onClick: () => setF({ show: '' }),
          },
          {
            key: 'missing',
            label: 'Missing punches',
            value: s?.missing ?? 0,
            help: 'Days with a clock-in but no clock-out (or the reverse). Shows the people they belong to.',
            ...pick('missing'),
            ...(s?.missing ? { tone: 'warn' } : {}),
          },
          {
            key: 'absent',
            label: 'Unexplained absences',
            value: s?.absent ?? 0,
            help: 'Working days with no attendance and no leave or time request. Unpaid unless explained.',
            ...pick('absent'),
            ...(s?.absent ? { tone: 'bad' } : {}),
          },
          {
            key: 'pending',
            label: 'Requests waiting',
            value: (s?.pendingLeave ?? 0) + (s?.pendingTime ?? 0),
            hint: s?.oldestPendingDays ? `oldest ${s.oldestPendingDays} days` : undefined,
            help: 'Leave and time requests in this period still waiting for approval. Approvers decide them in Approvals.',
            ...pick('pending'),
          },
        ]}
      />
      <Group justify="flex-end">
        <RemindAll
          kinds={show === 'pending' ? ['leave', 'time'] : show ? ['absent'] : ['absent', 'leave', 'time']}
          counts={q.data?.remind}
          from={from}
          to={to}
          filters={filters}
        />
      </Group>
      <DataTable
        rows={rows}
        rowKey={(r) => r.employeeId}
        caption="Attendance issues"
        pageSize={50}
        loading={q.loading}
        error={q.error}
        emptyTitle={show ? 'Nobody to show' : 'No attendance issues'}
        emptyHint={
          show
            ? 'No one in this period has this kind of issue. Choose another number on the strip to see the rest.'
            : "Everyone's punches, absences and requests for this period are in order."
        }
        columns={[
          {
            key: 'emp',
            header: 'Name',
            sortValue: (r) => r.name,
            sticky: true,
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
          },
          {
            key: 'missing',
            header: 'Missing punch',
            sortValue: (r) => r.missing.length || null,
            sortFirst: 'desc',
            render: (r) =>
              r.missing.length ? (
                <Tooltip multiline w={260} label={list(r.missing)}>
                  <Badge variant="light" color="yellow" size="sm">
                    {dayCount(r.missing.length)}
                  </Badge>
                </Tooltip>
              ) : (
                <Text size="sm" c="dimmed">
                  —
                </Text>
              ),
          },
          {
            key: 'absent',
            header: 'Absent, no request',
            sortValue: (r) => r.absent.length || null,
            sortFirst: 'desc',
            render: (r) =>
              r.absent.length ? (
                <Tooltip multiline w={260} label={list(r.absent)}>
                  <Badge variant="light" color="red" size="sm">
                    {dayCount(r.absent.length)}
                  </Badge>
                </Tooltip>
              ) : (
                <Text size="sm" c="dimmed">
                  —
                </Text>
              ),
          },
          {
            key: 'pending',
            header: 'Waiting for approval',
            sortValue: (r) => r.pending.length || null,
            sortFirst: 'desc',
            render: (r) =>
              r.pending.length ? (
                <Stack gap={4}>{r.pending.map(pending)}</Stack>
              ) : (
                <Text size="sm" c="dimmed">
                  —
                </Text>
              ),
          },
          {
            key: 'act',
            header: '',
            align: 'right',
            render: (r) =>
              r.missing.length || r.absent.length ? (
                <Button
                  size="xs"
                  variant="light"
                  leftSection={<IconBell size={14} stroke={1.6} />}
                  loading={busy === r.employeeId}
                  onClick={() => void nudge(r.employeeId, () => attendanceTools.nudgeEmployee(r.employeeId, from, to))}
                >
                  Remind
                </Button>
              ) : null,
          },
        ]}
      />
    </Stack>
  );
}
