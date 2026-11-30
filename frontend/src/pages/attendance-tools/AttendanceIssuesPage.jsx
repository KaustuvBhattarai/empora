import { Button, Group, SegmentedControl, Select, Stack, Tabs, Text, Tooltip } from '@mantine/core';
import { IconBell, IconBuilding, IconLayoutGrid } from '@tabler/icons-react';
import { adToBs, bsMonthBounds } from '@/lib/bs-calendar';
import { useState } from 'react';
import { attendanceTools } from '../../api/attendanceTools';
import { settings as settingsApi } from '../../api';
import { workforce } from '../../api/workforce';
import { BsMonthPicker } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { SectionTitle } from '../../components/PageHeader';
import { addDays, bsMonthLabel, fmtDateShort, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { EMPLOYMENT_STATUS, FILTER_KEYS, absentRows, approverCount, bulkMessage, pendingRows, progressText } from './issues';

const list = (dates) => dates.map(fmtDateShort).join(', ');
const dayCount = (n) => `${n} ${n === 1 ? 'day' : 'days'}`;
const none = (
  <Text size="sm" c="dimmed">
    —
  </Text>
);

// RigoHR's three tabs of Attendance Issues and Notifications.
const TABS = [
  { value: 'absent', label: 'Absent Employees' },
  { value: 'time', label: 'Pending Time Approvals' },
  { value: 'leave', label: 'Pending Leave Approvals' },
];

/**
 * Attendance issues and notifications (RigoHR's page of that name), before payroll: absences nobody has asked to cover
 * and missing punches, and leave and time requests still waiting with their step. Notify Employee / Notify Manager
 * remind one person, Notify All Employees / Notify All Managers everyone the tab lists, at most once a day each, in
 * the app, by push and by e-mail to people with an address. Managers see their team, HR everyone.
 * URL filters: `mode` = month|recent, `month` = the BS month as YYYY-MM (default the current month), `tab`, and the
 * filters (employee, branch, department, level, status, worker category).
 */
export default function AttendanceIssuesPage() {
  const now = adToBs(todayNpt());
  const [f, setF] = useUrlFilters({ mode: 'month', month: '', tab: 'absent', ...Object.fromEntries(FILTER_KEYS.map((k) => [k, ''])) });
  const mode = f.mode === 'recent' ? 'recent' : 'month';
  const m = /^(\d{4})-(\d{2})$/.exec(f.month);
  const month =
    m && Number(m[2]) >= 1 && Number(m[2]) <= 12 ? { year: Number(m[1]), month: Number(m[2]) } : { year: now.year, month: now.month };
  const setMonth = (v) =>
    setF({ month: v.year === now.year && v.month === now.month ? '' : `${v.year}-${String(v.month).padStart(2, '0')}` });
  const tab = TABS.some((t) => t.value === f.tab) ? f.tab : 'absent';
  const bounds = bsMonthBounds(month.year, month.month);
  const from = mode === 'month' ? bounds.startAd : addDays(todayNpt(), -13);
  const to = mode === 'month' ? bounds.endAd : todayNpt();
  const filters = Object.fromEntries(FILTER_KEYS.filter((k) => f[k]).map((k) => [k, f[k]]));
  const filterKey = JSON.stringify(filters);
  const q = useQuery(() => attendanceTools.issues(from, to, filters), [from, to, filterKey]);
  const branches = useQuery(() => settingsApi.branches(), []);
  const units = useQuery(() => settingsApi.orgUnits(), []);
  const cats = useQuery(() => workforce.categories().catch(() => null), []);
  const [busy, setBusy] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const all = q.data?.rows ?? [];
  const absent = absentRows(all);
  const waiting = { time: pendingRows(all, 'time'), leave: pendingRows(all, 'leave') };
  const count = { absent: absent.length, time: waiting.time.length, leave: waiting.leave.length };

  const branchOpts = (branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }));
  const unitOpts = (units.data?.orgUnits ?? [])
    .filter((u) => u.kind === 'department')
    .map((u) => ({ value: u.id, label: u.name_en }))
    .sort((a, b) => a.label.localeCompare(b.label));
  const levelOpts = (q.data?.levels ?? []).map((l) => ({ value: l, label: l }));
  const catOpts = (cats.data?.categories ?? []).map((c) => ({ value: c.id, label: c.name_en }));
  const setFilter = (k) => (v) => setF({ [k]: v ?? '' });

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
  const notifyAll = async () => {
    try {
      const r =
        confirm === 'absent'
          ? await attendanceTools.notifyAllEmployees(from, to, filters)
          : await attendanceTools.notifyAllManagers(from, to, filters, confirm);
      toast.ok(bulkMessage(r));
    } catch (e) {
      toast.err(e, 'Reminders not sent');
    }
  };

  const nameCell = (r) => (
    <div>
      <Text size="sm" fw={500}>
        {r.name}
      </Text>
      <Text size="xs" c="dimmed">
        {r.empCode}
      </Text>
    </div>
  );
  const dates = (key, label) => ({
    key,
    header: label,
    sortValue: (r) => r[key].length || null,
    sortFirst: 'desc',
    render: (r) =>
      r[key].length ? (
        <Tooltip multiline w={260} label={list(r[key])}>
          <Text size="sm">{dayCount(r[key].length)}</Text>
        </Tooltip>
      ) : (
        none
      ),
  });
  const approvalTable = (type) => (
    <DataTable
      rows={waiting[type]}
      rowKey={(p) => p.instanceId}
      caption={type === 'time' ? 'Pending time approvals' : 'Pending leave approvals'}
      pageSize={50}
      loading={q.loading}
      error={q.error}
      onRetry={q.reload}
      emptyTitle="Nothing waiting"
      emptyHint={`No ${type} request in this period is waiting for approval.`}
      columns={[
        { key: 'emp', header: 'Name', sortValue: (p) => p.name, sticky: true, render: nameCell },
        { key: 'label', header: type === 'time' ? 'Request' : 'Leave', render: (p) => p.label },
        {
          key: 'dates',
          header: 'Dates',
          nowrap: true,
          sortValue: (p) => p.from,
          render: (p) => (p.from === p.to ? fmtDateShort(p.from) : `${fmtDateShort(p.from)} to ${fmtDateShort(p.to)}`),
        },
        { key: 'progress', header: 'Progress', nowrap: true, sortValue: (p) => p.step, render: progressText },
        {
          key: 'on',
          header: 'Pending on',
          render: (p) => p.waitingOn.map((w) => w.name).join(', ') || 'Nobody',
        },
        {
          key: 'age',
          header: 'Days pending',
          align: 'right',
          sortValue: (p) => p.ageDays,
          sortFirst: 'desc',
          render: (p) => p.ageDays,
        },
        {
          key: 'act',
          header: '',
          align: 'right',
          render: (p) => (
            <Button
              size="xs"
              variant="default"
              leftSection={<IconBell size={14} stroke={1.6} />}
              loading={busy === p.instanceId}
              aria-label={`Notify ${p.waitingOn.map((w) => w.name).join(', ') || 'the approver'} about ${p.name}'s request`}
              onClick={() => void nudge(p.instanceId, () => attendanceTools.nudgeApprover(p.instanceId))}
            >
              Notify Manager
            </Button>
          ),
        },
      ]}
    />
  );

  const managers = confirm && confirm !== 'absent' ? approverCount(waiting[confirm]) : 0;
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
        Attendance issues and notifications{mode === 'month' ? `, ${bsMonthLabel(month.year, month.month)}` : ''}
      </SectionTitle>

      <Group gap="sm" align="flex-end" wrap="wrap">
        <EmployeePicker
          value={f.employeeId || null}
          onChange={setFilter('employeeId')}
          label="Employee"
          placeholder="Anyone"
          clearable
          style={{ flex: '1.3 1 190px', minWidth: 170 }}
        />
        <Select
          value={f.branchId || null}
          onChange={setFilter('branchId')}
          data={branchOpts}
          label="Branch"
          placeholder="All branches"
          leftSection={<IconBuilding size={15} stroke={1.6} />}
          clearable
          searchable
          style={{ flex: '1 1 150px', minWidth: 140 }}
        />
        <Select
          value={f.orgUnitId || null}
          onChange={setFilter('orgUnitId')}
          data={unitOpts}
          label="Department"
          placeholder="All departments"
          leftSection={<IconLayoutGrid size={15} stroke={1.6} />}
          clearable
          searchable
          style={{ flex: '1 1 160px', minWidth: 150 }}
        />
        <Select
          value={f.level || null}
          onChange={setFilter('level')}
          data={levelOpts}
          label="Level"
          placeholder="All levels"
          clearable
          searchable
          style={{ flex: '1 1 130px', minWidth: 120 }}
        />
        <Select
          value={f.employmentType || null}
          onChange={setFilter('employmentType')}
          data={EMPLOYMENT_STATUS}
          label="Status"
          placeholder="All"
          clearable
          style={{ flex: '1 1 130px', minWidth: 120 }}
        />
        {catOpts.length ? (
          <Select
            value={f.workerCategoryId || null}
            onChange={setFilter('workerCategoryId')}
            data={catOpts}
            label="Worker category"
            placeholder="All categories"
            clearable
            style={{ flex: '1 1 150px', minWidth: 140 }}
          />
        ) : null}
      </Group>

      <Tabs value={tab} onChange={(v) => v && setF({ tab: v === 'absent' ? '' : v })}>
        <Tabs.List>
          {TABS.map((t) => (
            <Tabs.Tab key={t.value} value={t.value}>
              {t.label}{' '}
              <Text span c="dimmed" size="sm">
                {count[t.value]}
              </Text>
            </Tabs.Tab>
          ))}
        </Tabs.List>
      </Tabs>

      <Group justify="flex-end">
        <Button
          variant="default"
          leftSection={<IconBell size={16} stroke={1.6} />}
          disabled={!count[tab] || q.loading}
          onClick={() => setConfirm(tab)}
        >
          {tab === 'absent' ? 'Notify All Employees' : 'Notify All Managers'}
        </Button>
      </Group>

      {tab === 'absent' ? (
        <DataTable
          rows={absent}
          rowKey={(r) => r.employeeId}
          caption="Absent employees"
          pageSize={50}
          loading={q.loading}
          error={q.error}
          onRetry={q.reload}
          emptyTitle="No absences to explain"
          emptyHint="Everyone's punches and absences in this period are in order, or have a request waiting."
          columns={[
            { key: 'emp', header: 'Name', sortValue: (r) => r.name, sticky: true, render: nameCell },
            dates('absent', 'Absent, no request'),
            dates('missing', 'Missing punch'),
            {
              key: 'act',
              header: '',
              align: 'right',
              render: (r) => (
                <Button
                  size="xs"
                  variant="default"
                  leftSection={<IconBell size={14} stroke={1.6} />}
                  loading={busy === r.employeeId}
                  aria-label={`Notify ${r.name}`}
                  onClick={() => void nudge(r.employeeId, () => attendanceTools.nudgeEmployee(r.employeeId, from, to))}
                >
                  Notify Employee
                </Button>
              ),
            },
          ]}
        />
      ) : (
        approvalTable(tab)
      )}

      <ConfirmDialog
        opened={!!confirm}
        title={confirm === 'absent' ? 'Notify all employees' : 'Notify all managers'}
        message={
          confirm === 'absent'
            ? `Remind the ${count.absent} ${count.absent === 1 ? 'person' : 'people'} listed to explain their absences and missing punches? Anyone already reminded today is skipped. Each gets an in-app and push message, and an e-mail when they have an address.`
            : `Remind the ${managers} ${managers === 1 ? 'approver' : 'approvers'} the ${confirm ? count[confirm] : 0} listed requests wait on? Each gets one message naming their requests; anyone already reminded today is skipped.`
        }
        confirmLabel="Send"
        color="brand"
        onConfirm={notifyAll}
        onClose={() => setConfirm(null)}
      />
    </Stack>
  );
}
