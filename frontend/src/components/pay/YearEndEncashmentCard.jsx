import { Card, Group, Stack, Switch, Text } from '@mantine/core';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { fmtAd } from '../../lib/format';
import { encashmentSummary, fmtDays } from '../../lib/leaveBalances';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { DataTable } from '../DataTable';

const NONE = () => Promise.resolve(null);

/**
 * Year-end leave encashment on the Inputs step (LV-3): the days the leave year end paid out and that wait for a pay
 * run. A regular run pays them when HR switches it on (calculate again afterwards); a final settlement always does.
 * Leave Encashment = days × basic ÷ the encashment divisor.
 */
export function YearEndEncashmentCard({ run, open, onChanged }) {
  const applies = ['regular', 'final_settlement'].includes(run.run_type);
  const q = useQuery(applies ? () => payApi.runLeaveEncashment(run.id) : NONE, [run.id, run.computed_at, applies]);
  const [busy, setBusy] = useState(false);
  const d = q.data;
  if (!applies || !d || (d.people === 0 && !d.included)) return null;
  const regular = run.run_type === 'regular';
  const toggle = async (include) => {
    setBusy(true);
    try {
      const r = await payApi.setRunLeaveEncashment(run.id, include);
      q.setData(r);
      toast.ok(
        r.recalculate
          ? 'Saved. Calculate the run again to update the payslips.'
          : include
            ? 'Year-end leave encashment is paid in this run.'
            : 'Year-end leave encashment is left for a later run.',
      );
      onChanged?.();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card withBorder padding="md">
      <Stack gap="sm">
        <Group justify="space-between" wrap="wrap" gap="sm" align="flex-start">
          <Stack gap={2} style={{ flex: 1, minWidth: 240 }}>
            <Text fw={600}>Year-end leave encashment</Text>
            <Text size="sm" c="dimmed">
              {encashmentSummary(d)} paid out by the leave year-end and waiting for a pay run.{' '}
              {regular
                ? 'Switch it on to pay it in this run, then calculate again.'
                : 'A final settlement always pays it with the leave encashed on leaving.'}
            </Text>
          </Stack>
          {regular ? (
            <Switch
              label="Pay in this run"
              checked={Boolean(d.included)}
              disabled={!open || busy}
              onChange={(e) => toggle(e.currentTarget.checked)}
            />
          ) : null}
        </Group>
        <DataTable
          rows={d.lines ?? []}
          rowKey={(r) => r.id}
          loading={q.loading}
          error={q.error}
          onRetry={q.reload}
          emptyTitle="Nothing waiting"
          columns={[
            {
              key: 'employee',
              header: 'Employee',
              render: (r) => (
                <Stack gap={0}>
                  <Text size="sm">{r.nameEn}</Text>
                  <Text size="xs" c="dimmed">
                    {r.empCode}
                  </Text>
                </Stack>
              ),
            },
            { key: 'type', header: 'Leave type', minWidth: 140, render: (r) => r.name },
            { key: 'end', header: 'Year ended', nowrap: true, render: (r) => fmtAd(r.yearEnd) },
            {
              key: 'bal',
              header: 'Balance',
              align: 'right',
              nowrap: true,
              render: (r) => <span className="num">{fmtDays(r.balance)}</span>,
            },
            {
              key: 'days',
              header: 'Days paid',
              align: 'right',
              nowrap: true,
              render: (r) => <span className="num">{fmtDays(r.days)}</span>,
            },
          ]}
        />
      </Stack>
    </Card>
  );
}
