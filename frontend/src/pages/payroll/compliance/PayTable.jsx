import { Group, Pagination, Paper, ScrollArea, Select, Table, Text, UnstyledButton } from '@mantine/core';
import { useState } from 'react';
import { EmptyState } from '../../../components/EmptyState';
import { isNumeric as numeric, payCell, sortRows } from '../../../lib/payTable';

const STICKY = { position: 'sticky', left: 0, zIndex: 1, background: 'var(--mantine-color-body)', whiteSpace: 'nowrap' };
const WEIGHT = { group: 600, sub: 500, total: 700, current: 500 };
const CHANGE = new Set(['change', 'pct']);

/**
 * The table of the pay-line reports (Pay Summary, Consolidated Salary Sheet, Pay Variance, Pay Trend, Annual Tax
 * Summary): the API's columns and rows, each row's `_kind` setting its weight (a group, a subtotal, a person, a change
 * row), and the API's `footer` rows (Grand Total, or the compare rows) at the bottom. `paging` adds the page controls
 * for a report paged on the server. `sortable` lets each header sort the rows (an arrow shows the order), and pages
 * them here, 20 to a page, for a report that sends every row.
 */
export function PayTable({ result, empty, paging, label, sortable = false }) {
  const [sort, setSort] = useState(null);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(20);
  if (!result) return null;
  if (!result.rows.length) return <EmptyState compact title={empty} />;
  const cols = result.columns.filter((c) => c.key !== 'employeeId');
  let rows = result.rows;
  if (sortable) {
    const by = sort && cols.find((c) => c.key === sort.key);
    const all = by ? sortRows(rows, by, sort.dir) : rows;
    const pages = Math.max(1, Math.ceil(all.length / size));
    const at = Math.min(page, pages);
    rows = all.slice((at - 1) * size, at * size);
    paging = { page: at, pages, total: all.length, pageSize: size, onPage: setPage, onSize: (n) => (setSize(n), setPage(1)) };
  }
  const order = (c) => (sort?.key === c.key ? sort.dir : null);
  const toggle = (c) => setSort(order(c) === 'asc' ? { key: c.key, dir: 'desc' } : { key: c.key, dir: 'asc' });
  const row = (r, n, Cell) => (
    <Table.Tr key={n}>
      {cols.map((c, i) => (
        <Cell
          key={c.key}
          ta={numeric(c) ? 'right' : 'left'}
          className={numeric(c) ? 'num' : undefined}
          fw={WEIGHT[r._kind]}
          c={CHANGE.has(r._kind) && numeric(c) ? 'dimmed' : undefined}
          style={i === 0 ? STICKY : { whiteSpace: 'nowrap' }}
        >
          {payCell(c, r)}
        </Cell>
      ))}
    </Table.Tr>
  );
  return (
    <>
      <Paper withBorder style={{ overflow: 'hidden' }}>
        <ScrollArea type="auto" viewportProps={{ tabIndex: 0, role: 'region', 'aria-label': label ?? 'Report' }}>
          <Table striped miw={Math.min(1600, cols.length * 120)} stickyHeader>
            <Table.Thead>
              <Table.Tr>
                {cols.map((c, i) => (
                  <Table.Th
                    key={c.key}
                    style={{ textAlign: numeric(c) ? 'right' : 'left', whiteSpace: 'nowrap', ...(i === 0 ? STICKY : {}) }}
                    aria-sort={sortable ? (order(c) === 'asc' ? 'ascending' : order(c) === 'desc' ? 'descending' : 'none') : undefined}
                  >
                    {sortable ? (
                      <UnstyledButton onClick={() => toggle(c)} fw={600} fz="sm">
                        {c.header}
                        {order(c) === 'asc' ? ' ↑' : order(c) === 'desc' ? ' ↓' : ''}
                      </UnstyledButton>
                    ) : (
                      c.header
                    )}
                  </Table.Th>
                ))}
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>{rows.map((r, n) => row(r, n, Table.Td))}</Table.Tbody>
            {result.footer?.length ? (
              <Table.Tfoot style={{ borderTop: '1px solid var(--hj-line)' }}>
                {result.footer.map((r, n) => row(r, n, Table.Th))}
              </Table.Tfoot>
            ) : null}
          </Table>
        </ScrollArea>
      </Paper>
      {paging ? (
        <Group justify="space-between" wrap="wrap">
          <Text size="sm" c="dimmed">
            {paging.total
              ? `${(paging.page - 1) * paging.pageSize + 1}–${Math.min(paging.page * paging.pageSize, paging.total)} of ${paging.total}.${result?.footer?.length ? ` The Grand Total covers all ${paging.total}.` : ''}`
              : ''}
          </Text>
          <Group gap="sm">
            <Select
              aria-label="Rows per page"
              data={['10', '20', '30', '40', '50']}
              value={String(paging.pageSize)}
              onChange={(v) => v && paging.onSize(Number(v))}
              allowDeselect={false}
              w={90}
            />
            {paging.pages > 1 ? <Pagination value={paging.page} onChange={paging.onPage} total={paging.pages} size="sm" /> : null}
          </Group>
        </Group>
      ) : null}
    </>
  );
}
