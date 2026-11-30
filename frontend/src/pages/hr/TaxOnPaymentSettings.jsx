import { Paper, Stack, Switch, Text } from '@mantine/core';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { SectionTitle } from '../../components/PageHeader';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

/**
 * Rigo's "Recover tax on payment" per pay head (PS-1), in Settings › Payroll: the tax a one-time payment on that head
 * causes is withheld when it is paid, not spread over the year. The same switch is on the head in Salary structures.
 */
export function TaxOnPaymentSettings() {
  const q = useQuery(() => payApi.components(), []);
  const [busy, setBusy] = useState(null);
  const heads = (q.data?.components ?? []).filter((c) => c.type === 'earning' && c.taxable && c.active !== false);
  const toggle = async (c, on) => {
    setBusy(c.code);
    try {
      // The edit sends the head's other settings back: a key left out would take its default.
      await payApi.updateComponent(c.code, {
        taxOnPayment: on,
        dependsOnPaymentDays: c.depends_on_payment_days,
        taxable: c.taxable,
        rounding: c.rounding,
        sortOrder: c.sort_order,
        active: c.active,
      });
      toast.ok(`${c.name_en}: tax ${on ? 'recovered on payment' : 'spread over the year'}.`);
      q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(null);
    }
  };
  if (!heads.length) return null;
  return (
    <Paper withBorder p="lg" radius="md" mt="lg">
      <Stack gap="sm">
        <SectionTitle>Recover tax on payment</SectionTitle>
        <Text size="sm" c="dimmed">
          For the heads switched on, the tax a payment causes is withheld in the month it is paid instead of being spread over the remaining
          months.
        </Text>
        {heads.map((c) => (
          <Switch
            key={c.code}
            label={`${c.name_en} (${c.code})`}
            description={c.tax_treatment === 'one_time' ? 'One time' : 'Regular'}
            checked={!!c.tax_on_payment}
            disabled={busy === c.code}
            onChange={(e) => toggle(c, e.currentTarget.checked)}
          />
        ))}
      </Stack>
    </Paper>
  );
}
