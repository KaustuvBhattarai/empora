import { Group, MultiSelect, Select, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { compliance } from '../../../api/compliance';
import { ChartCard } from '../../../components/charts/ChartCard';
import { LineChart } from '../../../components/charts/Charts';
import { compact, useVizColors } from '../../../components/charts/palette';
import { EmptyState } from '../../../components/EmptyState';
import { fmtMoney } from '../../../lib/format';
import { rangeParams } from '../../../lib/payrollReports';
import { scopeMissing } from '../../../lib/payTable';
import { toast } from '../../../lib/toast';
import { useQuery } from '../../../lib/useQuery';
import { DownloadButton, Failed, ReportHeading } from './PayLinesReports';
import { PayrollReportFilters } from './PayrollReportFilters';
import { PayTable } from './PayTable';

const SCOPES = [
  { value: 'employee', label: 'Employee' },
  { value: 'organization', label: 'Organization' },
  { value: 'branch', label: 'Branch' },
  { value: 'department', label: 'Department' },
  { value: 'level', label: 'Level' },
];

/**
 * Rigo's Pay Variance over a range: one row per locked run (bonus runs included) with every pay head, then Total,
 * Amount Change and % Change. Scope Employee (Rigo's default) adds Empora's reasons; Branch, Department and Level use
 * the branch, department or level chosen in the filters (the placement saved with each payslip).
 */
export function VarianceRangeReport({ ctx }) {
  const { range, q: shared, filters } = ctx;
  const [scope, setScope] = useState('employee');
  const span = rangeParams(range);
  const missing = scopeMissing(scope, filters);
  const params = span && !missing ? { ...span, scope, ...shared } : null;
  const key = JSON.stringify(params);
  const r = useQuery(() => (params ? compliance.report('pay-variance', params) : Promise.resolve(null)), [key]);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx}>
          <Select label="Scope" data={SCOPES} value={scope} onChange={(v) => v && setScope(v)} allowDeselect={false} w={160} />
        </PayrollReportFilters>
        <DownloadButton
          disabled={!params || !r.data?.rows?.length}
          onClick={() => compliance.reportCsv('pay-variance', params, `pay-variance-${span.from}-to-${span.to}.csv`)}
        />
      </Group>
      {!range ? (
        <EmptyState compact title="No locked pay run yet" />
      ) : missing ? (
        <EmptyState
          compact
          title={`Choose ${missing} in the filters`}
          hint={`Scope ${SCOPES.find((s) => s.value === scope).label} needs one.`}
        />
      ) : r.error ? (
        <Failed error={r.error} />
      ) : (
        <>
          <ReportHeading
            title={r.data?.heading ?? r.data?.title}
            subtitle={r.data ? `${r.data.heading ? `${r.data.title}, ` : ''}${r.data.subtitle}` : null}
          />
          <PayTable result={r.data} empty="No locked payslips in this range" label="Pay variance" />
        </>
      )}
    </Stack>
  );
}

/**
 * Rigo's Pay Trend Analysis: up to three components month by month for the organisation or one branch, department or
 * level, as a line chart with its table (Total, Amount Change, % Change).
 */
export function PayTrendReport({ ctx }) {
  const { range, q: shared, filters } = ctx;
  const colors = useVizColors();
  const [scope, setScope] = useState('organization');
  const [components, setComponents] = useState(['NET']);
  const span = rangeParams(range);
  const missing = scopeMissing(scope, filters);
  const params = span && !missing && components.length ? { ...span, scope, components: components.join(','), ...shared } : null;
  const key = JSON.stringify(params);
  const r = useQuery(() => (params ? compliance.report('pay-trend', params) : Promise.resolve(null)), [key]);
  const t = r.data;
  const [options, setOptions] = useState([]);
  if (t?.components && t.components !== options) setOptions(t.components);
  const comps = t ? t.columns.filter((c) => c.key !== 'period') : [];
  const download = () => compliance.reportCsv('pay-trend', params, `pay-trend-${span.from}-to-${span.to}.csv`);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx}>
          <Select
            label="Scope"
            data={SCOPES.filter((s) => s.value !== 'employee')}
            value={scope}
            onChange={(v) => v && setScope(v)}
            allowDeselect={false}
            w={160}
          />
          <MultiSelect
            label="Components to analyse"
            description="Up to 3"
            data={(options.length ? options : [{ code: 'NET', name: 'Net Salary' }]).map((o) => ({ value: o.code, label: o.name }))}
            value={components}
            onChange={(v) => (v.length > 3 ? toast.err('Choose up to 3 components.') : setComponents(v))}
            maxValues={3}
            searchable
            w={{ base: '100%', sm: 340 }}
          />
        </PayrollReportFilters>
        <DownloadButton disabled={!params || !t?.rows?.length} onClick={download} />
      </Group>
      {!range ? (
        <EmptyState compact title="No locked pay run yet" />
      ) : missing ? (
        <EmptyState compact title={`Choose ${missing} in the filters`} />
      ) : !components.length ? (
        <EmptyState compact title="Choose a component to analyse" />
      ) : r.error ? (
        <Failed error={r.error} />
      ) : t ? (
        <>
          <ChartCard
            title={t.title}
            subtitle={t.subtitle}
            order={2}
            legend={comps.map((c, i) => ({ label: c.header, color: colors.series[i] }))}
            onDownload={() => download().catch((e) => toast.err(e))}
            table={{
              columns: ['Period', ...comps.map((c) => c.header)],
              rows: t.rows.map((row) => [row.period, ...comps.map((c) => fmtMoney(row[c.key], { currency: false }))]),
            }}
            empty={t.rows.length ? undefined : <EmptyState compact title="No locked payslips in this range" />}
          >
            <LineChart
              ariaLabel={`${comps.map((c) => c.header).join(', ')} by month`}
              labels={t.rows.map((row) => row.period)}
              series={comps.map((c) => ({ key: c.key, label: c.header, values: t.rows.map((row) => Number(row[c.key])) }))}
              format={(v) => compact(v, true)}
            />
          </ChartCard>
          <Text size="sm" c="dimmed">
            Amount Change is the last month less the first; % Change divides it by the first month. Arrows show the direction.
          </Text>
          <PayTable result={t} empty="No locked payslips in this range" label="Pay trend" />
        </>
      ) : null}
    </Stack>
  );
}
