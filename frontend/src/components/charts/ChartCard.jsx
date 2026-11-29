import { ActionIcon, Group, Menu, Paper, Table, Text } from '@mantine/core';
import { IconChartBar, IconDots, IconDownload, IconTable } from '@tabler/icons-react';
import { useState } from 'react';

/**
 * A chart panel: title, one-line context, legend, and the same numbers as a table. The table view and the CSV download
 * sit in one "More" menu per card (audit 03 CHT-2), so a page of charts is not a page of switches.
 *
 * `id` names the card so a headline number can bring it into view (its title, `${id}-title`, takes focus);
 * `highlight` outlines it while it is the one a number pointed to. `footer` sits under the chart (a drill-down line).
 * `order` is the title's heading level (3 by default, under a section heading).
 */
export function ChartCard({ title, subtitle, legend, onDownload, table, children, empty, id, highlight, footer, order = 3 }) {
  const [view, setView] = useState('chart');
  return (
    <Paper
      withBorder
      p="lg"
      h="100%"
      id={id}
      style={highlight ? { outline: '2px solid var(--hj-accent-fill)', outlineOffset: 2, transition: 'outline-color .2s' } : undefined}
    >
      <Group justify="space-between" align="flex-start" wrap="nowrap" mb="sm" gap="xs">
        <div style={{ minWidth: 0 }}>
          {/* `order`: the heading level, 2 where the cards sit right under the page title (UX-013, Insights). */}
          <Text component={`h${order}`} fw={600} size="sm" m={0} id={id ? `${id}-title` : undefined} tabIndex={id ? -1 : undefined}>
            {title}
          </Text>
          {subtitle ? (
            <Text size="xs" c="dimmed">
              {subtitle}
            </Text>
          ) : null}
        </div>
        {table || onDownload ? (
          <Menu position="bottom-end" width={200}>
            <Menu.Target>
              <ActionIcon variant="subtle" color="gray" aria-label={`More for ${title}`} style={{ flex: 'none' }}>
                <IconDots size={16} stroke={1.8} />
              </ActionIcon>
            </Menu.Target>
            <Menu.Dropdown>
              {table ? (
                <Menu.Item
                  leftSection={view === 'chart' ? <IconTable size={15} stroke={1.6} /> : <IconChartBar size={15} stroke={1.6} />}
                  onClick={() => setView(view === 'chart' ? 'table' : 'chart')}
                >
                  {view === 'chart' ? 'Show as table' : 'Show as chart'}
                </Menu.Item>
              ) : null}
              {onDownload ? (
                <Menu.Item leftSection={<IconDownload size={15} stroke={1.6} />} onClick={onDownload}>
                  Download CSV
                </Menu.Item>
              ) : null}
            </Menu.Dropdown>
          </Menu>
        ) : null}
      </Group>
      {legend && legend.length > 1 && view === 'chart' ? (
        <div className="hj-legend" style={{ marginBottom: 8 }}>
          {legend.map((l) => (
            <span key={l.label} className="hj-legend-item">
              <i aria-hidden style={{ background: l.color }} />
              {l.label}
            </span>
          ))}
        </div>
      ) : null}
      {empty ??
        (view === 'table' && table ? (
          <Table.ScrollContainer minWidth={320} mah={260}>
            <Table striped withTableBorder={false} fz="xs" verticalSpacing={4}>
              <Table.Thead>
                <Table.Tr>
                  {table.columns.map((c, i) => (
                    <Table.Th key={c} ta={i ? 'right' : 'left'}>
                      {c}
                    </Table.Th>
                  ))}
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {table.rows.map((r, i) => (
                  <Table.Tr key={i}>
                    {r.map((v, j) => (
                      <Table.Td key={j} ta={j ? 'right' : 'left'} className={j ? 'num' : undefined}>
                        {v === null ? '—' : typeof v === 'number' ? v.toLocaleString('en-US') : v}
                      </Table.Td>
                    ))}
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        ) : (
          children
        ))}
      {footer && view === 'chart' && !empty ? footer : null}
    </Paper>
  );
}
