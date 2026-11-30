import { Paper, Stack } from '@mantine/core';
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
        <AssignTimeForm />
      </Paper>
    </Stack>
  );
}
