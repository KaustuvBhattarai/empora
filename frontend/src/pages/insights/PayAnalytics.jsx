import { Grid, Group, SegmentedControl, Select } from '@mantine/core';
import { useState } from 'react';
import { insights as api } from '../../api/insights';
import { ChartCard } from '../../components/charts/ChartCard';
import { ColumnChart, LineChart } from '../../components/charts/Charts';
import { useVizColors } from '../../components/charts/palette';
import { EmptyState } from '../../components/EmptyState';
import { SectionTitle } from '../../components/PageHeader';
import { METRICS, UNITS, componentTable, groupTable, scopeOptions, varianceTable } from '../../lib/payAnalytics';
import { toast } from '../../lib/toast';

const num = (v) => v.toLocaleString('en-US', { maximumFractionDigits: 2 });

/**
 * Rigo's Pay Analytics (PR-20) under People cost: pay components, branches and departments over the last three months
 * with locked pay, and the organisation's and departments' six-month variance. Amounts in thousands or lakhs; each
 * chart's table and download hold the same numbers. Branches and departments are where each payslip was paid.
 */
export function PayAnalytics({ pa, q, order = 2 }) {
  const c = useVizColors();
  const [unit, setUnit] = useState('thousands');
  const [metric, setMetric] = useState('gross');
  const [scope, setScope] = useState('organization');
  const u = UNITS[unit].short;
  const metricLabel = METRICS.find((m) => m.value === metric).label.toLowerCase();
  const dl =
    (dataset, extra = {}) =>
    () => {
      api.exportCsv(dataset, { ...q, unit, ...extra }).catch((e) => toast.err(e, 'Download failed'));
    };
  const none = !pa.months.length;
  const empty = none ? (
    <EmptyState compact title="No locked pay runs yet" hint="Pay analytics appear once a pay run is locked." />
  ) : undefined;
  const comp = componentTable(pa, scope, unit);
  const branches = groupTable(pa, pa.branches, metric, unit);
  const depts = groupTable(pa, pa.departments, metric, unit);
  const orgVar = varianceTable(pa, unit);
  const deptVar = varianceTable(pa, unit, metric);
  const short = (ms) => ms.map((m) => m.short);
  const monthSeries = (t) =>
    t.months.map((m, i) => ({ key: m.key, label: m.label, values: t.rows.map((r) => r.values[i]), color: c.series[i % c.series.length] }));
  const legendOf = (t) => t.months.map((m, i) => ({ label: m.label, color: c.series[i % c.series.length] }));
  const threeTable = (t, head) => ({ columns: [head, ...t.months.map((m) => m.label)], rows: t.rows.map((r) => [r.label, ...r.values]) });
  const varTable = (t, head) => ({
    columns: [head, ...t.months.map((m) => m.label), 'Change', 'Change %'],
    rows: t.rows.map((r) => [r.label, ...r.values, r.text ?? null, r.pct]),
  });
  const lines = (t) => t.rows.map((r, i) => ({ key: r.key, label: r.label, values: r.values, color: c.series[i % c.series.length] }));
  const options = scopeOptions(pa);
  const scopeName =
    scope === 'organization'
      ? 'the organisation'
      : (options.flatMap((o) => o.items ?? [o]).find((o) => o.value === scope)?.label ?? 'the organisation');

  return (
    <>
      <SectionTitle
        order={order}
        hint={`The last ${pa.months.length > 1 ? `${pa.months.length} months` : 'month'} with locked pay. Amounts in ${u}.`}
        actions={
          none ? null : (
            <Group gap="xs" wrap="wrap">
              <Select
                aria-label="Pay components for"
                data={options}
                value={scope}
                onChange={(v) => v && setScope(v)}
                allowDeselect={false}
                searchable
                w={200}
                size="xs"
              />
              <SegmentedControl size="xs" aria-label="Branch and department figure" data={METRICS} value={metric} onChange={setMetric} />
              <SegmentedControl
                size="xs"
                aria-label="Unit"
                data={Object.entries(UNITS).map(([value, x]) => ({ value, label: x.label }))}
                value={unit}
                onChange={setUnit}
              />
            </Group>
          )
        }
      >
        Pay analytics
      </SectionTitle>
      <Grid gap="lg">
        <Grid.Col span={{ base: 12, md: 6 }}>
          <ChartCard
            order={order + 1}
            title="Pay components"
            subtitle={`Gross, net and deductions for ${scopeName}, last 3 months, ${u}`}
            onDownload={dl('payComponents', { scope })}
            legend={legendOf(comp)}
            table={threeTable(comp, 'Component')}
            empty={empty}
          >
            <ColumnChart
              ariaLabel="Pay components by month"
              labels={comp.rows.map((r) => r.label)}
              series={monthSeries(comp)}
              format={num}
            />
          </ChartCard>
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 6 }}>
          <ChartCard
            order={order + 1}
            title="Pay by branch"
            subtitle={`${METRICS.find((m) => m.value === metric).label} pay per branch, last 3 months, ${u}`}
            onDownload={dl('payBranches', { metric })}
            legend={legendOf(branches)}
            table={threeTable(branches, 'Branch')}
            empty={empty}
          >
            <ColumnChart
              ariaLabel={`Branch ${metricLabel} pay by month`}
              labels={branches.rows.map((r) => r.label)}
              series={monthSeries(branches)}
              format={num}
            />
          </ChartCard>
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 6 }}>
          <ChartCard
            order={order + 1}
            title="Pay by department"
            subtitle={`${METRICS.find((m) => m.value === metric).label} pay per department, last 3 months, ${u}`}
            onDownload={dl('payDepartments', { metric })}
            legend={legendOf(depts)}
            table={threeTable(depts, 'Department')}
            empty={empty}
          >
            <ColumnChart
              ariaLabel={`Department ${metricLabel} pay by month`}
              labels={depts.rows.map((r) => r.label)}
              series={monthSeries(depts)}
              format={num}
            />
          </ChartCard>
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 6 }}>
          <ChartCard
            order={order + 1}
            title="Organisation pay variance"
            subtitle={`Each component month by month, ${u}. The table gives the change from the month before.`}
            onDownload={dl('payVariance')}
            legend={orgVar.rows.map((r, i) => ({ label: r.label, color: c.series[i % c.series.length] }))}
            table={varTable(orgVar, 'Component')}
            empty={empty}
          >
            <LineChart ariaLabel="Organisation pay components by month" labels={short(orgVar.months)} series={lines(orgVar)} format={num} />
          </ChartCard>
        </Grid.Col>
        <Grid.Col span={12}>
          <ChartCard
            order={order + 1}
            title="Department pay variance"
            subtitle={`${METRICS.find((m) => m.value === metric).label} pay per department month by month, ${u}. The table gives the change from the month before.`}
            onDownload={dl('payDepartmentVariance', { metric })}
            legend={deptVar.rows.map((r, i) => ({ label: r.label, color: c.series[i % c.series.length] }))}
            table={varTable(deptVar, 'Department')}
            empty={empty}
          >
            <LineChart
              ariaLabel={`Department ${metricLabel} pay by month`}
              labels={short(deptVar.months)}
              series={lines(deptVar)}
              format={num}
            />
          </ChartCard>
        </Grid.Col>
      </Grid>
    </>
  );
}
