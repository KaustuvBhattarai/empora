import { Alert, Group, Stack, Text } from '@mantine/core';
import { IconInfoCircle } from '@tabler/icons-react';
import { compliance } from '../../../api/compliance';
import { EmptyState } from '../../../components/EmptyState';
import { useQuery } from '../../../lib/useQuery';
import { DownloadButton, Failed, ReportHeading } from './PayLinesReports';
import { PayrollReportFilters } from './PayrollReportFilters';
import { PayTable } from './PayTable';

/**
 * Rigo's Remote Area Employees: for a fiscal year, each remote-area stint with its dates (BS), days, place, class and
 * amount. A person's amounts add up to the remote-area deduction in their tax working; someone with a class on their
 * profile and no posting gets the whole year.
 */
export function RemoteAreaReport({ ctx }) {
  const { fy, q: shared } = ctx;
  const params = fy ? { fiscalYearStart: fy, ...shared } : null;
  const key = JSON.stringify(params);
  const r = useQuery(() => (params ? compliance.report('remote-area', params) : Promise.resolve(null)), [key]);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx} />
        <DownloadButton
          disabled={!params || !r.data?.rows?.length}
          onClick={() => compliance.reportCsv('remote-area', params, `${r.data?.filename ?? 'remote-area-employees'}.csv`)}
        />
      </Group>
      <Text size="sm" c="dimmed">
        Postings are kept on each employee&rsquo;s Pay tab. Each stint is worth its class amount for its days in the year, as the tax rules
        in force set it.
      </Text>
      {(r.data?.notes ?? []).map((n) => (
        <Alert key={n} variant="light" color="gray" icon={<IconInfoCircle size={18} />}>
          {n}
        </Alert>
      ))}
      {!fy ? (
        <EmptyState compact title="No locked pay run yet" />
      ) : r.error ? (
        <Failed error={r.error} />
      ) : (
        <>
          <ReportHeading title={r.data?.title} subtitle={r.data?.subtitle} />
          <PayTable result={r.data} empty="Nobody worked in a remote area this year" label="Remote area employees" sortable />
        </>
      )}
    </Stack>
  );
}
