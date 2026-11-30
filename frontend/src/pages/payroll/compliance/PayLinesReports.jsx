import { Alert, Button, Group, MultiSelect, Paper, Select, SimpleGrid, Stack, Table, Text, Title } from '@mantine/core';
import { IconDownload } from '@tabler/icons-react';
import { useState } from 'react';
import { compliance } from '../../../api/compliance';
import { EmptyState } from '../../../components/EmptyState';
import { fmtMoney } from '../../../lib/format';
import { monthOptions, monthValue, parseMonth, rangeParams } from '../../../lib/payrollReports';
import { toast } from '../../../lib/toast';
import { useQuery } from '../../../lib/useQuery';
import { PayrollReportFilters } from './PayrollReportFilters';
import { PayTable } from './PayTable';

const ICON = { size: 16, stroke: 1.6 };

export function Failed({ error }) {
  return (
    <Alert color="red" variant="light">
      {String(error)}
    </Alert>
  );
}

export function DownloadButton({ onClick, label = 'Download', disabled }) {
  return (
    <Button
      variant="default"
      leftSection={<IconDownload {...ICON} />}
      disabled={disabled}
      onClick={() => onClick().catch((e) => toast.err(e))}
    >
      {label}
    </Button>
  );
}

/** A report's title and subtitle as Rigo heads it ("Branch Summary", "Ashwin 2083"). */
export function ReportHeading({ title, subtitle }) {
  if (!title) return null;
  return (
    <div>
      <Title order={4}>{title}</Title>
      {subtitle ? (
        <Text size="sm" c="dimmed">
          {subtitle}
        </Text>
      ) : null}
    </div>
  );
}

const DIMENSIONS = [
  { value: 'branch', label: 'Branch' },
  { value: 'department', label: 'Department' },
  { value: 'level', label: 'Level' },
  { value: 'unit', label: 'Unit' },
  { value: 'title', label: 'Job Title' },
];

const COLUMNS = [
  { value: 'everything', label: 'Everything' },
  { value: 'incomes', label: 'Incomes Only' },
  { value: 'deductions', label: 'Deductions Only' },
  { value: 'net', label: 'Net Pay Only' },
  { value: 'select', label: 'Select Components' },
];

/**
 * Rigo's Pay Summary for a pay month: Summarize by, Group by, Employee details, Compare with (only with Group by None,
 * as at Rigo) and Columns to show; Select Components picks the heads.
 */
export function PaySummaryReport({ ctx }) {
  const { month, q: shared, periods } = ctx;
  const [summarize, setSummarize] = useState('branch');
  const [groupBy, setGroupBy] = useState('none');
  const [employees, setEmployees] = useState('hide');
  const [compare, setCompare] = useState(null);
  const [columns, setColumns] = useState('everything');
  const [components, setComponents] = useState([]);
  const cmp = groupBy === 'none' && employees === 'hide' ? parseMonth(compare) : null;
  const ready = month && (columns !== 'select' || components.length);
  const params = ready
    ? {
        bsYear: month.year,
        bsMonth: month.month,
        summarize,
        groupBy: groupBy === summarize ? 'none' : groupBy,
        employees,
        columns,
        ...(columns === 'select' ? { components: components.join(',') } : {}),
        ...(cmp ? { compareYear: cmp.year, compareMonth: cmp.month } : {}),
        ...shared,
      }
    : null;
  const key = JSON.stringify(params);
  const r = useQuery(() => (params ? compliance.report('pay-summary', params) : Promise.resolve(null)), [key]);
  const heads = r.data?.heads ?? [];
  const others = monthOptions(periods).filter((o) => !month || o.value !== monthValue(month.year, month.month));
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx} />
        <DownloadButton
          disabled={!params || !r.data?.rows?.length}
          onClick={() =>
            compliance.reportCsv('pay-summary', params, `pay-summary-${month.year}-${String(month.month).padStart(2, '0')}.csv`)
          }
        />
      </Group>
      <Group gap="sm" align="flex-end" wrap="wrap">
        <Select
          label="Summarize by"
          data={DIMENSIONS}
          value={summarize}
          onChange={(v) => v && setSummarize(v)}
          allowDeselect={false}
          w={150}
        />
        <Select
          label="Group by"
          data={[{ value: 'none', label: 'None' }, ...DIMENSIONS.filter((d) => d.value !== 'branch' && d.value !== summarize)]}
          value={groupBy === summarize ? 'none' : groupBy}
          onChange={(v) => v && setGroupBy(v)}
          allowDeselect={false}
          w={150}
        />
        <Select
          label="Employee details"
          data={[
            { value: 'hide', label: 'Do not show' },
            { value: 'show', label: 'Show' },
          ]}
          value={employees}
          onChange={(v) => v && setEmployees(v)}
          allowDeselect={false}
          w={150}
        />
        {groupBy === 'none' && employees === 'hide' ? (
          <Select label="Compare with" placeholder="No comparison" data={others} value={compare} onChange={setCompare} clearable w={170} />
        ) : null}
        <Select label="Columns to show" data={COLUMNS} value={columns} onChange={(v) => v && setColumns(v)} allowDeselect={false} w={180} />
        {columns === 'select' ? (
          <MultiSelect
            label="Components"
            placeholder={components.length ? undefined : 'Choose pay heads'}
            data={heads.map((h) => ({ value: h.code, label: `${h.name} (${h.type === 'income' ? 'Income' : 'Deduction'})` }))}
            value={components}
            onChange={setComponents}
            searchable
            w={{ base: '100%', sm: 360 }}
          />
        ) : null}
      </Group>
      {!month ? (
        <EmptyState compact title="No locked pay run yet" />
      ) : r.error ? (
        <Failed error={r.error} />
      ) : !ready ? (
        <EmptyState compact title="Choose the pay heads to show" />
      ) : (
        <>
          <ReportHeading title={r.data?.title} subtitle={r.data?.subtitle} />
          <PayTable result={r.data} empty="No locked payslips for these filters" label="Pay summary" />
        </>
      )}
    </Stack>
  );
}

const SCOPES = [
  { value: 'everything', label: 'Everything' },
  { value: 'incomes', label: 'All Incomes' },
  { value: 'gross', label: 'Gross Salary' },
  { value: 'deductions', label: 'All Deductions' },
  { value: 'retirement', label: 'Retirement Fund' },
  { value: 'taxes', label: 'Taxes' },
  { value: 'net', label: 'Net Pay' },
];

/** Rigo's Consolidated Salary Sheet over a range of months, paged on the server with a Grand Total over every row. */
export function ConsolidatedReport({ ctx }) {
  const { range, q: shared } = ctx;
  const [scope, setScope] = useState('everything');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const span = rangeParams(range);
  const base = span ? { ...span, scope, ...shared } : null;
  const baseKey = JSON.stringify(base);
  // A new range, scope or filter starts again at page 1.
  const [seen, setSeen] = useState(baseKey);
  if (seen !== baseKey) {
    setSeen(baseKey);
    setPage(1);
  }
  const params = base ? { ...base, page, pageSize } : null;
  const key = JSON.stringify(params);
  const r = useQuery(() => (params ? compliance.report('consolidated', params) : Promise.resolve(null)), [key]);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx}>
          <Select label="Scope" data={SCOPES} value={scope} onChange={(v) => v && setScope(v)} allowDeselect={false} w={170} />
        </PayrollReportFilters>
        <DownloadButton
          disabled={!base || !r.data?.total}
          onClick={() => compliance.reportCsv('consolidated', base, `consolidated-salary-sheet-${span.from}-to-${span.to}.csv`)}
        />
      </Group>
      <Text size="sm" c="dimmed">
        Periods counts the months with a locked regular payslip, of the months in the range. Addition and Separation show a joining or
        leaving date inside the range.
      </Text>
      {!range ? (
        <EmptyState compact title="No locked pay run yet" />
      ) : r.error ? (
        <Failed error={r.error} />
      ) : (
        <>
          <ReportHeading title={r.data?.title} subtitle={r.data?.subtitle} />
          <PayTable
            result={r.data}
            empty="No locked payslips in this range"
            label="Consolidated salary sheet"
            paging={
              r.data
                ? {
                    page: r.data.page,
                    pages: r.data.pages,
                    total: r.data.total,
                    pageSize: r.data.pageSize,
                    onPage: setPage,
                    onSize: (n) => {
                      setPageSize(n);
                      setPage(1);
                    },
                  }
                : null
            }
          />
        </>
      )}
    </Stack>
  );
}

function AbstractTable({ head, rows, totalLabel, total }) {
  return (
    <Paper withBorder style={{ overflow: 'hidden' }}>
      <Table>
        {head ? (
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{head}</Table.Th>
              <Table.Th ta="right">Amount</Table.Th>
            </Table.Tr>
          </Table.Thead>
        ) : null}
        <Table.Tbody>
          {rows.map((x) => (
            <Table.Tr key={x.code ?? x.name}>
              <Table.Td>{x.name}</Table.Td>
              <Table.Td ta="right" className="num">
                {fmtMoney(x.amount, { currency: false })}
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
        {totalLabel ? (
          <Table.Tfoot>
            <Table.Tr>
              <Table.Th>{totalLabel}</Table.Th>
              <Table.Th ta="right" className="num">
                {fmtMoney(total, { currency: false })}
              </Table.Th>
            </Table.Tr>
          </Table.Tfoot>
        ) : null}
      </Table>
    </Paper>
  );
}

/** Rigo's Salary Abstract: four small tables (incomes, deductions, net salary paid, payment mode) for a pay month. */
export function AbstractReport({ ctx }) {
  const { month, q: shared } = ctx;
  const params = month ? { bsYear: month.year, bsMonth: month.month, ...shared } : null;
  const key = JSON.stringify(params);
  const r = useQuery(() => (params ? compliance.report('abstract', params) : Promise.resolve(null)), [key]);
  const a = r.data;
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx} />
        <DownloadButton
          disabled={!params || !a?.employees}
          onClick={() =>
            compliance.reportCsv('abstract', params, `salary-abstract-${month.year}-${String(month.month).padStart(2, '0')}.csv`)
          }
        />
      </Group>
      {!month ? (
        <EmptyState compact title="No locked pay run yet" />
      ) : r.error ? (
        <Failed error={r.error} />
      ) : !a ? null : !a.employees ? (
        <EmptyState compact title="No data found for the filters applied" />
      ) : (
        <>
          <ReportHeading title={a.title} subtitle={a.subtitle} />
          <SimpleGrid cols={{ base: 1, md: 2 }} spacing="lg" style={{ alignItems: 'start' }}>
            <Stack>
              <AbstractTable head="Incomes" rows={a.incomes} totalLabel="Incomes Total" total={a.incomesTotal} />
              <AbstractTable head="Deductions" rows={a.deductions} totalLabel="Deductions Total" total={a.deductionsTotal} />
            </Stack>
            <Stack>
              <AbstractTable rows={[{ name: 'Net Salary Paid', amount: a.netPaid }]} />
              <AbstractTable head="Payment Mode" rows={a.paymentModes} totalLabel="Total Paid" total={a.totalPaid} />
            </Stack>
          </SimpleGrid>
        </>
      )}
    </Stack>
  );
}
