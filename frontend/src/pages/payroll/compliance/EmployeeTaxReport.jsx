import { Group, Paper, ScrollArea, SegmentedControl, Select, Stack, Table, Text } from '@mantine/core';
import { useState } from 'react';
import { compliance } from '../../../api/compliance';
import { BsMonthPicker } from '../../../components/BsDatePicker';
import { EmployeePicker } from '../../../components/EmployeePicker';
import { EmptyState } from '../../../components/EmptyState';
import { fmtMoney, safeAdToBs, todayNpt } from '../../../lib/format';
import { useQuery } from '../../../lib/useQuery';

/** Rigo's Employee Tax Summary: one month's tax, Particulars | Amount | Description, as the payslip stored it (PR-14). */
function Summary({ emp, ym }) {
  const q = useQuery(() => (emp ? compliance.employeeTax(emp, ym.year, ym.month) : Promise.resolve(null)), [emp, ym.year, ym.month]);
  if (!emp) return <EmptyState compact title="Choose an employee" hint="Their tax for the month is worked out line by line." />;
  if (q.error) return <EmptyState compact title="No payslip" hint={String(q.error)} />;
  const rows = q.data?.rows ?? [];
  return (
    <Paper withBorder>
      <Table>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>Particulars</Table.Th>
            <Table.Th ta="right">Amount</Table.Th>
            <Table.Th>Description</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {rows.map((r) => (
            <Table.Tr key={r.key}>
              <Table.Td fw={r.key === 'tdsThisMonth' || r.key === 'annualTax' ? 600 : undefined}>{r.particulars}</Table.Td>
              <Table.Td ta="right" className="num">
                {fmtMoney(r.amount, { currency: false })}
              </Table.Td>
              <Table.Td>
                <Text size="sm" c="dimmed">
                  {r.description}
                </Text>
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
      {q.data ? (
        <Text size="xs" c="dimmed" p="sm">
          {q.data.status === 'Actual' ? 'From the locked payslip.' : 'From the calculated payslip; the run is not locked yet.'}
        </Text>
      ) : null}
    </Paper>
  );
}

/** Rigo's Employee Annual Tax Details: one column per month, headed Actual or Forecast (PR-14). */
function Annual({ emp, fy }) {
  const q = useQuery(() => (emp ? compliance.employeeAnnualTax(emp, fy) : Promise.resolve(null)), [emp, fy]);
  if (!emp) return <EmptyState compact title="Choose an employee" hint="Their tax for each month of the fiscal year." />;
  const months = q.data?.months ?? [];
  return (
    <Paper withBorder style={{ overflow: 'hidden' }}>
      <ScrollArea type="auto">
        <Table>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Particulars</Table.Th>
              {months.map((m) => (
                <Table.Th key={m.label} ta="right">
                  <Text size="sm" fw={600}>
                    {m.label}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {m.kind}
                  </Text>
                </Table.Th>
              ))}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {(q.data?.rows ?? []).map((r) => (
              <Table.Tr key={r.key}>
                <Table.Td>{r.particulars}</Table.Td>
                {months.map((m) => (
                  <Table.Td key={m.label} ta="right" className="num">
                    {fmtMoney(m.values[r.key], { currency: false })}
                  </Table.Td>
                ))}
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </ScrollArea>
    </Paper>
  );
}

export function EmployeeTaxReport({ fy, setFy, fyOptions }) {
  const bs = safeAdToBs(todayNpt());
  const [emp, setEmp] = useState(null);
  const [view, setView] = useState('month');
  const [ym, setYm] = useState({ year: bs?.year ?? 2083, month: bs?.month ?? 4 });
  return (
    <Stack gap="md">
      <Group align="flex-end" wrap="wrap">
        <EmployeePicker value={emp} onChange={setEmp} status="all" />
        <SegmentedControl
          value={view}
          onChange={setView}
          data={[
            { value: 'month', label: 'Tax summary' },
            { value: 'year', label: 'Annual tax details' },
          ]}
        />
        {view === 'month' ? (
          <BsMonthPicker label="Month" value={ym} onChange={setYm} />
        ) : (
          <Select label="Fiscal year" data={fyOptions} value={String(fy)} onChange={(v) => v && setFy(Number(v))} w={140} />
        )}
      </Group>
      {view === 'month' ? <Summary emp={emp} ym={ym} /> : <Annual emp={emp} fy={fy} />}
    </Stack>
  );
}
