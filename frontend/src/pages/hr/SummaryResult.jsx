import { SegmentedControl, Stack, Table, Text } from '@mantine/core';
import { useState } from 'react';
import { ChartCard } from '../../components/charts/ChartCard';
import { ColumnChart, HBars } from '../../components/charts/Charts';
import { useVizColors } from '../../components/charts/palette';
import { summaryChart, summaryText } from './reportSummary';

const num = (v) => (v === null || v === undefined || v === '' ? '—' : typeof v === 'number' ? v.toLocaleString('en-US') : String(v));

/**
 * A builder summary (RigoHR's Employee Count): the counts as a table, subtotal and total rows in semibold, or as a
 * chart with the same numbers (stacked columns by the pivot, or bars), which also has a table view and the CSV.
 */
export function SummaryResult({ result, noun, onDownload }) {
  const [view, setView] = useState('table');
  const c = useVizColors();
  const chart = summaryChart(result);
  const title = summaryText(result, noun);
  return (
    <Stack gap="xs">
      <SegmentedControl
        w={200}
        size="xs"
        aria-label="Show the summary as"
        data={[
          { value: 'table', label: 'Table' },
          { value: 'chart', label: 'Chart' },
        ]}
        value={view}
        onChange={setView}
      />
      {view === 'table' ? (
        <Table.ScrollContainer minWidth={420} mah={640}>
          <Table withTableBorder striped={false} fz="sm" verticalSpacing={6} stickyHeader>
            <Table.Caption>{title}</Table.Caption>
            <Table.Thead>
              <Table.Tr>
                {result.columns.map((col) => (
                  <Table.Th key={col.key} ta={col.type === 'number' ? 'right' : 'left'}>
                    {col.header}
                  </Table.Th>
                ))}
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {result.rows.map((r, i) => (
                <Table.Tr key={i} fw={r.rowKind === 'group' ? undefined : 600}>
                  {result.columns.map((col) => (
                    <Table.Td
                      key={col.key}
                      ta={col.type === 'number' ? 'right' : 'left'}
                      className={col.type === 'number' ? 'num' : undefined}
                    >
                      {col.type === 'number' ? num(r[col.key]) : (r[col.key] ?? '')}
                    </Table.Td>
                  ))}
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      ) : (
        <ChartCard
          title={title}
          subtitle={result.summary?.pivot ? `Each column split by ${result.summary.pivot}` : undefined}
          legend={chart.series.map((s, k) => ({ label: s.label, color: c.series[k % c.series.length] }))}
          table={chart.table}
          onDownload={onDownload}
          order={2}
          empty={
            chart.labels.length === 0 ? (
              <Text size="sm" c="dimmed">
                Nothing to count.
              </Text>
            ) : undefined
          }
        >
          {chart.kind === 'columns' ? (
            <ColumnChart ariaLabel={title} labels={chart.labels} series={chart.series} stacked height={260} />
          ) : (
            <HBars data={chart.bars} max={chart.bars.length} />
          )}
        </ChartCard>
      )}
    </Stack>
  );
}
