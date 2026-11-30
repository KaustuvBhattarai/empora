import { Button, Group, Paper, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { SectionTitle } from '../../components/PageHeader';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

/**
 * SST on its own payslip line (PR-2), in Settings › Payroll. Until a payroll admin opts in, a company that had payroll
 * before keeps income tax and SST together on one TDS line. The tax withheld is the same either way, and locked payslips
 * keep what they show; the split starts with the next pay run.
 */
export function SstSplitSettings() {
  const q = useQuery(() => payApi.sstSplit(), []);
  const [busy, setBusy] = useState(false);
  if (!q.data) return null;
  const turnOn = async () => {
    setBusy(true);
    try {
      await payApi.enableSstSplit();
      toast.ok('SST shows as its own deduction from the next pay run.');
      q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Paper withBorder p="lg" radius="md" mt="lg">
      <Stack gap="sm">
        <SectionTitle>Social security tax</SectionTitle>
        {q.data.separate ? (
          <Text size="sm" c="dimmed">
            Payslips show social security tax (SST) and income tax as two deductions.
          </Text>
        ) : (
          <>
            <Text size="sm" c="dimmed">
              Payslips show social security tax (SST) and income tax together as one TDS deduction. Showing SST on its own changes no
              amount: the total tax stays the same and locked payslips are kept as they are. It applies from the next pay run.
            </Text>
            <Group>
              <Button variant="default" loading={busy} onClick={turnOn}>
                Show SST as its own deduction
              </Button>
            </Group>
          </>
        )}
      </Stack>
    </Paper>
  );
}
