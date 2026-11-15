import { Alert, Anchor, Button, Group, Stack, Text } from '@mantine/core';
import { IconDownload, IconInfoCircle } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { payroll as payApi } from '../../api';
import { BsMonthPicker } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { bsMonthLabel, fmtAd, safeAdToBs, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const ICON = { size: 16, stroke: 1.6 };

/**
 * Payroll: people with a salary for the month and working days that nothing schedules (no shift assignment, roster
 * row or approved shift change), so HR can fix shifts and rosters before the pay run (SEC-C-05).
 * URL parameters: `year` and `month` (BS), default the current month.
 */
export default function NoShiftReportPage() {
  const today = safeAdToBs(todayNpt());
  const [f, setF] = useUrlFilters({ year: today?.year ?? 2083, month: today?.month ?? 1 });
  const q = useQuery(() => payApi.noShift(f.year, f.month), [f.year, f.month]);
  const d = q.data;
  const label = bsMonthLabel(f.year, f.month);
  return (
    <Stack gap="lg">
      <PageHeader
        title="Employees without a shift"
        subtitle="People with a salary for the month who have working days with no shift assignment, roster or approved shift change. Assign a shift or roster them before the pay run: until the company decides how such days are paid, the run stops at pre-flight."
        actions={
          <Button
            variant="default"
            leftSection={<IconDownload {...ICON} />}
            disabled={!d?.rows.length}
            onClick={() => payApi.noShiftCsv(f.year, f.month).catch((e) => toast.err(e))}
          >
            Download CSV
          </Button>
        }
      />
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <BsMonthPicker label="Month" value={{ year: f.year, month: f.month }} onChange={(m) => setF({ year: m.year, month: m.month })} />
        <Group gap="md">
          <Anchor component={Link} to="/settings/shifts" size="sm">
            Assign shifts
          </Anchor>
          <Anchor component={Link} to="/attendance/rosters" size="sm">
            Rosters
          </Anchor>
          <Anchor component={Link} to="/settings?tab=payroll" size="sm">
            How such days are paid
          </Anchor>
        </Group>
      </Group>
      {d ? (
        <StatStrip
          stats={[
            {
              key: 'people',
              label: 'People without a shift',
              value: d.totals.employees,
              help: `Salaried people with at least one working day in ${label} that no shift assignment, roster row or approved shift change covers.`,
            },
            {
              key: 'days',
              label: 'Days with no shift',
              value: d.totals.daysWithoutShift,
              help: 'Their employed days in the month with nothing scheduled, from the schedule itself (weekly offs included).',
            },
            {
              key: 'unscheduled',
              label: 'Unscheduled in attendance',
              value: d.totals.unscheduledDays,
              help: 'Working days that attendance already shows as Unscheduled. They are paid as the company decided in Settings > Payroll.',
            },
            {
              key: 'salaried',
              label: 'Salaried people',
              value: d.salaried,
              help: 'Everyone with a salary assignment for the month, the people this report checks.',
            },
          ]}
        />
      ) : null}
      {d?.period.attendanceLocked ? (
        <Alert variant="light" color="gray" icon={<IconInfoCircle {...ICON} />}>
          Attendance for {label} is locked: assigning shifts now changes later months only.
        </Alert>
      ) : null}
      <DataTable
        rows={d?.rows ?? []}
        rowKey={(r) => r.employeeId}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        rowHref={(r) => `/employees/${r.employeeId}`}
        rowLabel={(r) => `Open ${r.name}`}
        emptyTitle={`Everyone salaried has a shift in ${label}`}
        emptyHint="Every working day of every salaried person is covered by a shift assignment, a roster row or an approved shift change."
        columns={[
          {
            key: 'name',
            header: 'Employee',
            render: (r) => (
              <>
                <Text size="sm" fw={500}>
                  {r.name}
                </Text>
                <Text size="xs" c="dimmed">
                  {r.empCode}
                </Text>
              </>
            ),
          },
          { key: 'department', header: 'Department', hideOnMobile: true },
          { key: 'currentShift', header: 'Shift assignment' },
          {
            key: 'daysWithoutShift',
            header: 'Days with no shift',
            align: 'right',
            render: (r) => (
              <Text size="sm" fw={600} className="num">
                {r.daysWithoutShift} of {r.daysEmployed}
              </Text>
            ),
          },
          {
            key: 'firstDayWithoutShift',
            header: 'From',
            nowrap: true,
            render: (r) => (r.firstDayWithoutShift ? fmtAd(r.firstDayWithoutShift) : '—'),
          },
          {
            key: 'unscheduledDays',
            header: 'Unscheduled in attendance',
            align: 'right',
            render: (r) => <span className="num">{r.unscheduledDays}</span>,
          },
          {
            key: 'missingDays',
            header: 'Days not calculated',
            align: 'right',
            hideOnMobile: true,
            render: (r) => <span className="num">{r.missingDays}</span>,
          },
        ]}
      />
    </Stack>
  );
}
