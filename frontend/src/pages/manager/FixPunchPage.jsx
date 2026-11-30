import { Paper, Stack } from '@mantine/core';
import { useSearchParams } from 'react-router-dom';
import { useAuth } from '../../auth/AuthProvider';
import { PageHeader } from '../../components/PageHeader';
import { AssignTimeForm } from '../../components/TimeLines';

/**
 * Assign time (RigoHR's Assign Time): an employee's check-in and check-out on one or more days, beside what the device
 * recorded. HR's assignment is approved at once and audited (or sent through the employee's chain on request); a
 * manager's goes through the employee's approval chain.
 */
export default function FixPunchPage() {
  const { hasRole } = useAuth();
  const isHr = hasRole('hr');
  // "Fix time" on a day (Who's in) opens this page with the person and the date filled in.
  const [params] = useSearchParams();
  const date = params.get('date') ?? '';
  return (
    <Stack gap={0} maw={720}>
      <PageHeader
        title="Assign time"
        subtitle={
          isHr
            ? 'Set the check-in and check-out an employee missed, on one or more days. It is approved at once and written to the audit log.'
            : 'Set the check-in and check-out an employee missed, on one or more days. It is sent through their approval chain.'
        }
      />
      <Paper withBorder p="lg">
        <AssignTimeForm
          initialEmployeeId={params.get('employeeId') || null}
          initialDate={/^\d{4}-\d{2}-\d{2}$/.test(date) ? date : undefined}
        />
      </Paper>
    </Stack>
  );
}
