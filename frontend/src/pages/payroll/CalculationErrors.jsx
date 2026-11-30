import { Anchor, Modal, Stack, Text } from '@mantine/core';
import { Link } from 'react-router-dom';
import { DataTable } from '../../components/DataTable';

/**
 * Rigo's Save Calculation result when a calculation stops: every employee whose pay could not be worked out, with the
 * field, the issue, how to resolve it and a link to where it is resolved. Nothing was saved.
 */
export function CalculationErrors({ errors, onClose }) {
  const n = new Set((errors ?? []).map((e) => e.employeeId)).size;
  return (
    <Modal
      opened={!!errors}
      onClose={onClose}
      title={`Calculation stopped: ${n} ${n === 1 ? 'employee needs' : 'employees need'} fixing`}
      centered
      size="xl"
    >
      <Stack>
        <Text size="sm" c="dimmed">
          No payslip was saved. Fix each one and calculate again.
        </Text>
        <DataTable
          rows={errors ?? []}
          rowKey={(e) => `${e.employeeId}-${e.field}-${e.issue}`}
          columns={[
            {
              key: 'emp',
              header: 'Employee',
              render: (e) => (
                <>
                  <Text size="sm" fw={500}>
                    {e.name}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {e.empCode}
                  </Text>
                </>
              ),
            },
            { key: 'field', header: 'Field', render: (e) => e.field },
            { key: 'issue', header: 'Issue', render: (e) => <Text size="sm">{e.issue}</Text> },
            {
              key: 'fix',
              header: 'How to resolve',
              render: (e) => (
                <Anchor component={Link} to={e.link} size="sm" onClick={onClose}>
                  {e.fix}
                </Anchor>
              ),
            },
          ]}
        />
      </Stack>
    </Modal>
  );
}
