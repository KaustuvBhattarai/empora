import { MultiSelect, SegmentedControl, Select, Stack, Text, Group } from '@mantine/core';
import { useState } from 'react';
import { compliance } from '../../../api/compliance';
import { EmptyState } from '../../../components/EmptyState';
import { rangeParams } from '../../../lib/payrollReports';
import { useQuery } from '../../../lib/useQuery';
import { DownloadButton, Failed, ReportHeading } from './PayLinesReports';
import { PayrollReportFilters } from './PayrollReportFilters';
import { PayTable } from './PayTable';

/**
 * Rigo's Annual Tax Summary: the TDS and SST tabs over a range of months, with Add on tax shown separately (each add-on
 * run its own column, after its month) or combined in months.
 */
export function TaxSummaryReport({ ctx }) {
  const { range, q: shared } = ctx;
  const [tax, setTax] = useState('tds');
  const [addOn, setAddOn] = useState('separate');
  const span = rangeParams(range);
  const params = span ? { ...span, tax, addOn, ...shared } : null;
  const key = JSON.stringify(params);
  const r = useQuery(() => (params ? compliance.report('tax-summary', params) : Promise.resolve(null)), [key]);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx}>
          <Select
            label="Add on tax"
            data={[
              { value: 'separate', label: 'Show separately' },
              { value: 'combined', label: 'Combine in months' },
            ]}
            value={addOn}
            onChange={(v) => v && setAddOn(v)}
            allowDeselect={false}
            w={180}
          />
        </PayrollReportFilters>
        <DownloadButton
          disabled={!params || !r.data?.rows?.length}
          onClick={() => compliance.reportCsv('tax-summary', params, `tax-summary-${tax}-${span.from}-to-${span.to}.csv`)}
        />
      </Group>
      <SegmentedControl
        value={tax}
        onChange={setTax}
        data={[
          { value: 'tds', label: 'TDS' },
          { value: 'sst', label: 'SST' },
        ]}
        aria-label="Tax"
        style={{ alignSelf: 'flex-start' }}
      />
      <Text size="sm" c="dimmed">
        {tax === 'sst' ? 'Social security tax (the 1% band)' : 'Income tax'} withheld from each person in each pay month, split as the e-TDS
        deposit sheets split it, so each month&rsquo;s total matches its deposit sheet.
      </Text>
      {!range ? (
        <EmptyState compact title="No locked pay run yet" />
      ) : r.error ? (
        <Failed error={r.error} />
      ) : (
        <>
          <ReportHeading title={r.data?.title} subtitle={r.data?.subtitle} />
          <PayTable result={r.data} empty="No locked payslips in this range" label="Tax summary" />
        </>
      )}
    </Stack>
  );
}

/** Rigo's Retirement Fund Statement: one employee's fund deductions month by month; Total adds up the fund columns. */
export function RetirementStatementReport({ ctx }) {
  const { range, filters } = ctx;
  const [show, setShow] = useState('all');
  const [funds, setFunds] = useState([]);
  const span = rangeParams(range);
  const employeeId = filters.employeeId || null;
  const picked = show === 'select' && funds.length ? { funds: funds.join(',') } : {};
  const params = span && employeeId ? { ...span, employeeId, ...picked } : null;
  const key = JSON.stringify(params);
  const r = useQuery(() => (params ? compliance.report('retirement-statement', params) : Promise.resolve(null)), [key]);
  const available = r.data?.funds ?? [];
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx}>
          <Select
            label="Columns to show"
            data={[
              { value: 'all', label: 'All Retirement Funds' },
              { value: 'select', label: 'Select Components' },
            ]}
            value={show}
            onChange={(v) => v && setShow(v)}
            allowDeselect={false}
            w={200}
          />
          {show === 'select' ? (
            <MultiSelect
              label="Funds"
              placeholder={funds.length ? undefined : 'All funds'}
              data={available.map((f) => ({ value: f.code, label: f.name }))}
              value={funds}
              onChange={setFunds}
              w={{ base: '100%', sm: 280 }}
            />
          ) : null}
        </PayrollReportFilters>
        <DownloadButton
          disabled={!params || !r.data?.rows?.length}
          onClick={() => compliance.reportCsv('retirement-statement', params, `retirement-fund-statement-${span.from}-to-${span.to}.csv`)}
        />
      </Group>
      {!range ? (
        <EmptyState compact title="No locked pay run yet" />
      ) : !employeeId ? (
        <EmptyState compact title="Choose an employee" hint="The statement is for one employee at a time." />
      ) : r.error ? (
        <Failed error={r.error} />
      ) : (
        <>
          <ReportHeading title={r.data?.heading} subtitle={r.data ? `${r.data.title}, ${r.data.subtitle}` : null} />
          <PayTable result={r.data} empty="No retirement fund deductions in this range" label="Retirement fund statement" />
        </>
      )}
    </Stack>
  );
}
