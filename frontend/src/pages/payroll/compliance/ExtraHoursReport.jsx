import { Group, SegmentedControl, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { compliance } from '../../../api/compliance';
import { DateField } from '../../../components/BsDatePicker';
import { EmptyState } from '../../../components/EmptyState';
import { bsMonthBounds } from '../../../lib/bs-calendar';
import { useQuery } from '../../../lib/useQuery';
import { DownloadButton, Failed, ReportHeading } from './PayLinesReports';
import { PayrollReportFilters } from './PayrollReportFilters';
import { PayTable } from './PayTable';

/**
 * Rigo's Extra Work Hours with pay: for a date range (picked in BS or AD), each person's paid overtime by overtime
 * type, with the days, the time and the pay, and the totals. The pay is the OT line that paid the hours.
 */
export function ExtraHoursReport({ ctx }) {
  const { month, q: shared } = ctx;
  const bounds = month ? bsMonthBounds(month.year, month.month) : null;
  const [calendar, setCalendar] = useState('bs');
  const [picked, setPicked] = useState({ from: null, to: null });
  const from = picked.from ?? bounds?.startAd ?? null;
  const to = picked.to ?? bounds?.endAd ?? null;
  const params = from && to ? { from, to, ...shared } : null;
  const key = JSON.stringify(params);
  const r = useQuery(() => (params ? compliance.report('extra-hours', params) : Promise.resolve(null)), [key]);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx} uses={ctx.uses.filter((u) => u !== 'month')}>
          <SegmentedControl
            aria-label="Calendar"
            data={[
              { value: 'bs', label: 'BS' },
              { value: 'ad', label: 'AD' },
            ]}
            value={calendar}
            onChange={setCalendar}
          />
          <DateField label="From" calendar={calendar} value={from} onChange={(v) => setPicked((p) => ({ ...p, from: v }))} w={170} />
          <DateField label="To" calendar={calendar} value={to} onChange={(v) => setPicked((p) => ({ ...p, to: v }))} w={170} />
        </PayrollReportFilters>
        <DownloadButton
          disabled={!params || !r.data?.rows?.length}
          onClick={() => compliance.reportCsv('extra-hours', params, `extra-work-hours-${from}-to-${to}.csv`)}
        />
      </Group>
      <Text size="sm" c="dimmed">
        Overtime paid by locked pay runs, by the day it was worked. Each type is the kind of day, paid at its own rate; the pay is the
        payslip&rsquo;s OT line shared among the hours it paid.
      </Text>
      {!params ? (
        <EmptyState compact title="Choose a date range" />
      ) : r.error ? (
        <Failed error={r.error} />
      ) : (
        <>
          <ReportHeading title={r.data?.title} subtitle={r.data?.subtitle} />
          <PayTable result={r.data} empty="No paid overtime in this range" label="Extra work hours" sortable />
        </>
      )}
    </Stack>
  );
}
