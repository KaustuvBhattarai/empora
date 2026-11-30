import { Group, Select, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { compliance } from '../../../api/compliance';
import { EmptyState } from '../../../components/EmptyState';
import { rangeParams } from '../../../lib/payrollReports';
import { useQuery } from '../../../lib/useQuery';
import { DownloadButton, Failed, ReportHeading } from './PayLinesReports';
import { PayrollReportFilters } from './PayrollReportFilters';
import { PayTable } from './PayTable';

/**
 * Rigo's Custom Retirement Fund: one fund (a pay head marked as a retirement fund in Payroll setup > Components) month
 * by month over a range, with each person's Status and a Grand Total. The fund is required, as at Rigo.
 */
export function CustomFundReport({ ctx }) {
  const { range, q: shared } = ctx;
  const [code, setCode] = useState(null);
  const span = rangeParams(range);
  const funds = useQuery(() => compliance.report('custom-fund', {}), []);
  const options = (funds.data?.funds ?? []).map((f) => ({ value: f.code, label: f.name }));
  const params = span && code ? { ...span, code, ...shared } : null;
  const key = JSON.stringify(params);
  const r = useQuery(() => (params ? compliance.report('custom-fund', params) : Promise.resolve(null)), [key]);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx}>
          <Select
            label="Custom Retirement Fund"
            placeholder={options.length ? 'Choose a fund' : 'No fund set up'}
            data={options}
            value={code}
            onChange={setCode}
            required
            searchable
            w={240}
          />
        </PayrollReportFilters>
        <DownloadButton
          disabled={!params || !r.data?.rows?.length}
          onClick={() =>
            compliance.reportCsv('custom-fund', params, `custom-retirement-fund-${code.toLowerCase()}-${span.from}-to-${span.to}.csv`)
          }
        />
      </Group>
      {funds.error ? (
        <Failed error={funds.error} />
      ) : funds.data && !options.length ? (
        <EmptyState
          compact
          title="No custom retirement fund yet"
          hint="Mark a pay head as a retirement fund in Payroll setup > Components to report it here and on the Other Fund deposit sheet."
        />
      ) : !range ? (
        <EmptyState compact title="No locked pay run yet" />
      ) : !code ? (
        <Text size="sm" c="dimmed">
          Choose the fund, then the starting and ending periods.
        </Text>
      ) : r.error ? (
        <Failed error={r.error} />
      ) : (
        <>
          <ReportHeading title={r.data?.title} subtitle={r.data?.subtitle} />
          <PayTable result={r.data} empty="No contributions to this fund in the range" label="Custom retirement fund" />
        </>
      )}
    </Stack>
  );
}
