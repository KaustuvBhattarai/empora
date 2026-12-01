import { Button, Group, Stack, Text } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { workforce } from '../../api/workforce';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { REQUEST_STATUS, unitsText } from '../../lib/allowanceTypes';
import { fmtDateLong, fmtMoney } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { AllowanceRequestDrawer } from '../payroll/allowanceParts';

/** The employee's own allowance requests (Rigo's Allowance Request): ask, follow the decision, see what was paid. */
export default function MyAllowancesPage() {
  const q = useQuery(() => workforce.myAllowanceRequests(), []);
  const [asking, setAsking] = useState(false);
  const [cancelRow, setCancelRow] = useState(null);
  const rows = q.data?.requests ?? [];
  return (
    <Stack gap="md">
      <PageHeader
        title="My allowances"
        subtitle="Ask for an allowance your company offers. Once approved, it is paid on your next payslip."
        actions={
          <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setAsking(true)}>
            Request an allowance
          </Button>
        }
      />
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle="No allowance requests"
        emptyHint="Ask for an allowance, such as a site or field allowance, when your company offers one."
        columns={[
          {
            key: 'type',
            header: 'Allowance',
            render: (r) => (
              <>
                <Text size="sm" fw={500}>
                  {r.typeName}
                </Text>
                <Text size="xs" c="dimmed">
                  {r.reason}
                </Text>
              </>
            ),
          },
          {
            key: 'dates',
            header: 'Dates',
            render: (r) => (r.fromDate === r.toDate ? fmtDateLong(r.fromDate) : `${fmtDateLong(r.fromDate)} to ${fmtDateLong(r.toDate)}`),
          },
          { key: 'units', header: 'Asked for', render: (r) => unitsText(r.units, r.unit) },
          { key: 'status', header: 'Status', render: (r) => <StatusBadge status={r.status} label={REQUEST_STATUS[r.status]} /> },
          { key: 'paid', header: 'Paid', align: 'right', render: (r) => (r.paidAmount ? fmtMoney(r.paidAmount) : '—') },
          {
            key: 'a',
            header: '',
            align: 'right',
            render: (r) =>
              r.status === 'pending' ? (
                <Group gap={4} justify="flex-end">
                  <Button size="compact-xs" variant="subtle" color="red" onClick={() => setCancelRow(r)}>
                    Cancel
                  </Button>
                </Group>
              ) : null,
          },
        ]}
      />
      <AllowanceRequestDrawer
        pastDays={q.data?.pastDatedDays ?? null}
        opened={asking}
        onClose={() => setAsking(false)}
        onSaved={() => {
          setAsking(false);
          q.reload();
        }}
      />
      <ConfirmDialog
        opened={!!cancelRow}
        title="Cancel this request?"
        message={cancelRow ? `Your request for ${cancelRow.typeName} is withdrawn.` : ''}
        confirmLabel="Cancel request"
        onClose={() => setCancelRow(null)}
        onConfirm={async () => {
          try {
            await workforce.cancelAllowanceRequest(cancelRow.id);
            toast.ok('Request cancelled.');
            setCancelRow(null);
            q.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
      />
    </Stack>
  );
}
