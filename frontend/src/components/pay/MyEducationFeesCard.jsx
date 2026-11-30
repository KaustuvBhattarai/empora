import { Button, Group, Paper, Stack, Text } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { fmtMoney } from '../../lib/format';
import { capHints } from '../../lib/taxCaps';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { DataTable } from '../DataTable';
import { StatusPill } from '../StatusBadge';
import { EducationFeeSheet } from './EducationFeeSheet';
import { feeState, paymentDateText } from './educationFee';

const money = (v) => fmtMoney(v, { currency: false });

/** The employee's children education fees for the fiscal year, on Tax savings (Rigo: Children Education Fee). */
export function MyEducationFeesCard({ fy }) {
  const q = useQuery(() => payApi.myEducationFees(fy), [fy]);
  const [adding, setAdding] = useState(false);
  if (q.error || !q.data) return null;
  const d = q.data;
  const withdraw = async (id) => {
    try {
      await payApi.cancelMyEducationFee(id);
      toast.ok('Request withdrawn.');
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Paper withBorder p="md">
      <Stack gap="sm">
        <Group justify="space-between" align="flex-start">
          <Stack gap={2}>
            <Text fw={600}>Children education fees</Text>
            <Text size="xs" c="dimmed">
              {capHints({ educationFee: d.rule }).educationFee}. Approved this year: NPR {money(d.paid)} paid, NPR {money(d.eligible)}{' '}
              deducted.
            </Text>
          </Stack>
          <Button size="xs" variant="default" leftSection={<IconPlus size={14} stroke={1.6} />} onClick={() => setAdding(true)}>
            New entry
          </Button>
        </Group>
        {d.entries.length ? (
          <DataTable
            rows={d.entries}
            rowKey={(r) => r.id}
            columns={[
              { key: 'child', header: 'Paid for', render: (r) => r.child.name },
              { key: 'paidOn', header: 'Payment date', render: (r) => paymentDateText(r) },
              { key: 'paid', header: 'Amount', align: 'right', render: (r) => money(r.paid) },
              {
                key: 'state',
                header: 'State',
                render: (r) => <StatusPill tone={feeState(r.state).tone}>{feeState(r.state).label}</StatusPill>,
              },
              {
                key: 'actions',
                header: '',
                render: (r) =>
                  r.state === 'request' || r.state === 'recommended' ? (
                    <Button size="xs" variant="subtle" color="gray" onClick={() => withdraw(r.id)}>
                      Withdraw
                    </Button>
                  ) : null,
              },
            ]}
          />
        ) : (
          <Text size="sm" c="dimmed">
            {d.children.length ? 'No fees entered for this year.' : 'Add your son or daughter to your family details to claim their fees.'}
          </Text>
        )}
      </Stack>
      <EducationFeeSheet
        opened={adding}
        onClose={() => setAdding(false)}
        onSaved={q.reload}
        fiscalYears={[d.fiscalYearStart]}
        ownChildren={d.children}
      />
    </Paper>
  );
}
