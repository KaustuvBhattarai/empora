import { Group, Select, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { compliance } from '../../../api/compliance';
import { EmptyState } from '../../../components/EmptyState';
import { fmtDateShort, fmtTime, nptDateOf } from '../../../lib/format';
import { useQuery } from '../../../lib/useQuery';
import { DownloadButton, Failed } from './PayLinesReports';
import { PayrollReportFilters } from './PayrollReportFilters';
import { PayTable } from './PayTable';

/**
 * Rigo's Adjustment in Payroll: the one-time amounts added to the month's locked runs, each against the head it
 * changed (Calculated Amount + Adjustment = Final Amount), who added it, when and why. Adjustment head narrows it to
 * one head, labelled with its type as at Rigo ("Basic Salary (Income)").
 */
export function AdjustmentsReport({ ctx }) {
  const { month, q: shared } = ctx;
  const [component, setComponent] = useState(null);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const base = month ? { bsYear: month.year, bsMonth: month.month, ...shared, ...(component ? { component } : {}) } : null;
  const baseKey = JSON.stringify(base);
  // A new month, head or filter starts again at page 1.
  const [seen, setSeen] = useState(baseKey);
  if (seen !== baseKey) {
    setSeen(baseKey);
    setPage(1);
  }
  const params = base ? { ...base, page, pageSize } : null;
  const key = JSON.stringify(params);
  const r = useQuery(() => (params ? compliance.report('adjustments', params) : Promise.resolve(null)), [key]);
  const [heads, setHeads] = useState([]);
  if (r.data?.heads && r.data.heads !== heads) setHeads(r.data.heads);
  const result = r.data
    ? {
        ...r.data,
        rows: r.data.rows.map((x) => ({
          ...x,
          adjustedAt: x.adjustedAt ? `${fmtDateShort(nptDateOf(x.adjustedAt))}, ${fmtTime(x.adjustedAt)}` : '',
        })),
      }
    : null;
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx}>
          <Select
            label="Adjustment head"
            placeholder="All heads"
            data={heads.map((h) => ({ value: h.code, label: h.label }))}
            value={component}
            onChange={setComponent}
            clearable
            searchable
            w={240}
          />
        </PayrollReportFilters>
        <DownloadButton
          disabled={!base || !r.data?.total}
          onClick={() => compliance.reportCsv('adjustments', base, `adjustments-${month.year}-${String(month.month).padStart(2, '0')}.csv`)}
        />
      </Group>
      <Text size="sm" c="dimmed">
        One-time amounts HR added to the month&rsquo;s locked pay runs. Calculated Amount is the head without them, so Calculated Amount
        plus Adjustment is the Final Amount on the payslip. An edited amount shows as it is now; the audit log keeps what it was.
      </Text>
      {!month ? (
        <EmptyState compact title="No locked pay run yet" />
      ) : r.error ? (
        <Failed error={r.error} />
      ) : (
        <PayTable
          result={result}
          empty="No adjustments in this month"
          label="Adjustments"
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
      )}
    </Stack>
  );
}
