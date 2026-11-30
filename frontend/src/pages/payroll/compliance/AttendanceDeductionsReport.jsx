import { Group, Stack, Text } from '@mantine/core';
import { compliance } from '../../../api/compliance';
import { EmptyState } from '../../../components/EmptyState';
import { useQuery } from '../../../lib/useQuery';
import { DownloadButton, Failed, ReportHeading } from './PayLinesReports';
import { PayrollReportFilters } from './PayrollReportFilters';
import { PayTable } from './PayTable';

/**
 * Rigo's Attendance Deduction Amount: the pay each person lost to absence (ABS) and leave without pay (LWP) in the
 * month's locked salary payslips, with the BS dates, the salary the deduction is worked from and the amount, read
 * from the payslip lines. Every column sorts.
 */
export function AttendanceDeductionsReport({ ctx }) {
  const { month, q: shared } = ctx;
  const params = month ? { bsYear: month.year, bsMonth: month.month, ...shared } : null;
  const key = JSON.stringify(params);
  const r = useQuery(() => (params ? compliance.report('attendance-deductions', params) : Promise.resolve(null)), [key]);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx} />
        <DownloadButton
          disabled={!params || !r.data?.rows?.length}
          onClick={() =>
            compliance.reportCsv(
              'attendance-deductions',
              params,
              `attendance-deduction-amount-${month.year}-${String(month.month).padStart(2, '0')}.csv`,
            )
          }
        />
      </Group>
      <Text size="sm" c="dimmed">
        CM is this month and PM days carried in from an earlier month; Empora pays each month&rsquo;s own attendance, so PM stays 0. Late
        penalty days and unpaid days with nothing scheduled count under ABS. The deduction is what the payslip&rsquo;s heads lost to these
        days.
      </Text>
      {!month ? (
        <EmptyState compact title="No locked pay run yet" />
      ) : r.error ? (
        <Failed error={r.error} />
      ) : (
        <>
          <ReportHeading title={r.data?.title} subtitle={r.data?.subtitle} />
          <PayTable result={r.data} empty="Nobody lost pay to attendance this month" label="Attendance deductions" sortable />
        </>
      )}
    </Stack>
  );
}
