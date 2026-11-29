import { Alert, Select, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { workforce } from '../../api/workforce';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { bsMonthLabel, fmtMoney } from '../../lib/format';
import { useQuery } from '../../lib/useQuery';

const money = (key, header) => ({
  key,
  header,
  align: 'right',
  render: (r) => <span className="num">{fmtMoney(r[key], { currency: false })}</span>,
});

/**
 * A pay run's labour cost by cost centre (docs/industrial-baseline.md §6): each payslip counts under the cost centre the
 * person was paid under, as the payslip recorded it when the run was calculated.
 */
export default function CostCentreTotalsPage() {
  const runs = useQuery(() => payApi.runs(), []);
  const computed = (runs.data?.runs ?? []).filter((r) => r.computed_at);
  const [runId, setRunId] = useState(null);
  const chosen = runId ?? computed[0]?.id ?? null;
  const q = useQuery(() => (chosen ? workforce.costCentreTotals(chosen) : Promise.resolve(null)), [chosen]);
  const label = (r) =>
    `${r.bs_year && r.bs_month ? bsMonthLabel(r.bs_year, r.bs_month) : r.created_at.slice(0, 10)} · ${r.run_type.replace('_', ' ')}${
      r.locked_at ? '' : ' (not locked)'
    }`;
  const rows = q.data?.costCentres ?? [];
  const total = q.data?.total;
  const unrecorded = rows.some((r) => !r.recorded);
  return (
    <Stack gap="lg">
      <PageHeader
        title="Labour cost by cost centre"
        subtitle="Gross pay, overtime, allowances and employer contributions of a pay run, by the cost centre each person was paid under."
        actions={
          <Select
            placeholder="Pick a pay run"
            data={computed.map((r) => ({ value: r.id, label: label(r) }))}
            value={chosen}
            onChange={setRunId}
            w={280}
          />
        }
      />
      {unrecorded ? (
        <Alert color="gray" variant="light">
          Some payslips were calculated before Empora kept the cost centre on each payslip. Calculate the run again (while it is not locked)
          to place them.
        </Alert>
      ) : null}
      <DataTable
        rows={rows}
        rowKey={(r) => r.costCentreId ?? r.costCentre}
        loading={q.loading || runs.loading}
        error={q.error}
        emptyTitle={chosen ? 'No payslips in this run' : 'No calculated pay runs yet'}
        emptyHint="Cost centres are set on org units and on each person’s placement (People > Org structure)."
        columns={[
          {
            key: 'cc',
            header: 'Cost centre',
            render: (r) => (
              <Text size="sm" fw={r.costCentreId ? 500 : 400} c={r.costCentreId ? undefined : 'dimmed'}>
                {r.costCentre}
              </Text>
            ),
          },
          { key: 'headcount', header: 'People', align: 'right', render: (r) => r.headcount },
          money('gross', 'Gross'),
          money('overtime', 'Overtime'),
          money('allowances', 'Allowances'),
          money('employerContributions', 'Employer contributions'),
          money('labourCost', 'Labour cost'),
          money('net', 'Net pay'),
        ]}
      />
      {total && rows.length ? (
        <Text size="sm" c="dimmed">
          Total: {total.headcount} people, labour cost {fmtMoney(total.labourCost)} (gross {fmtMoney(total.gross)} plus employer
          contributions {fmtMoney(total.employerContributions)}).
        </Text>
      ) : null}
    </Stack>
  );
}
