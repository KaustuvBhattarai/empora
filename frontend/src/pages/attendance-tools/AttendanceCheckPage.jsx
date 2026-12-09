import { Stack } from '@mantine/core';
import { EmployeePicker } from '../../components/EmployeePicker';
import { EmptyState } from '../../components/EmptyState';
import { PageHeader } from '../../components/PageHeader';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { EmployeeAttendanceTab } from '../hr/EmployeeAttendanceTab';

/**
 * RigoHR's Employee Attendance Check (AT-8) as a page of its own: choose an employee, then the Attendance tab of their
 * record (the month's counts, the type filter, each day with its fix and the download). The employee stays in the URL.
 */
export default function AttendanceCheckPage() {
  const [f, setFilters] = useUrlFilters({ employee: '' });
  return (
    <Stack gap="lg">
      <PageHeader title="Employee attendance check" subtitle="One employee's days for a month, with the counts and a fix on each day." />
      <EmployeePicker value={f.employee || null} onChange={(v) => setFilters({ employee: v ?? '' })} maw={420} />
      {f.employee ? (
        <EmployeeAttendanceTab key={f.employee} employeeId={f.employee} />
      ) : (
        <EmptyState title="Choose an employee" hint="Their attendance for this month opens here." compact />
      )}
    </Stack>
  );
}
