import { Paper, ScrollArea, Table } from '@mantine/core';
import { EmptyState } from '../../../components/EmptyState';
import { fmtMoney } from '../../../lib/format';
import { MONEY_KEYS } from '../../../lib/payrollReports';

/** A report table: money columns (a column the API marks `money`, or a known money key) right-aligned and totalled in
 * a Grand Total row, from the API's `grandTotal` when it sends one; the first column stays in place while the table
 * scrolls sideways. `dash` shows a zero amount as "–" (Rigo's sheets do). */
export function ReportTable({ result, empty, dash = false }) {
  if (!result) return null;
  if (!result.rows.length) return <EmptyState compact title={empty} />;
  const cols = result.columns.filter((c) => c.key !== 'employeeId');
  const moneyKeys = new Set(cols.filter((c) => c.money || MONEY_KEYS.test(c.key)).map((c) => c.key));
  const money = (k) => moneyKeys.has(k);
  const total = (k) => result.grandTotal?.[k] ?? result.rows.reduce((a, r) => a + Number(r[k] || 0), 0);
  const sticky = (i) =>
    i === 0 ? { position: 'sticky', left: 0, zIndex: 1, background: 'var(--mantine-color-body)', whiteSpace: 'nowrap' } : {};
  const cell = (c, v) => {
    if (!money(c.key) || v === '' || v === null || v === undefined) return v;
    if (dash && Number(v) === 0) return '–';
    return fmtMoney(v, { currency: false });
  };
  return (
    <Paper withBorder style={{ overflow: 'hidden' }}>
      <ScrollArea type="auto">
        <Table striped miw={Math.min(1400, cols.length * 130)} stickyHeader>
          <Table.Thead>
            <Table.Tr>
              {cols.map((c, i) => (
                <Table.Th key={c.key} style={{ textAlign: money(c.key) ? 'right' : 'left', whiteSpace: 'nowrap', ...sticky(i) }}>
                  {c.header}
                </Table.Th>
              ))}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {result.rows.map((r, n) => (
              <Table.Tr key={n}>
                {cols.map((c, i) => (
                  <Table.Td key={c.key} ta={money(c.key) ? 'right' : 'left'} className={money(c.key) ? 'num' : undefined} style={sticky(i)}>
                    {cell(c, r[c.key])}
                  </Table.Td>
                ))}
              </Table.Tr>
            ))}
          </Table.Tbody>
          <Table.Tfoot>
            <Table.Tr>
              {cols.map((c, i) => (
                <Table.Th key={c.key} ta={money(c.key) ? 'right' : 'left'} className="num" style={sticky(i)}>
                  {i === 0
                    ? `Grand Total (${result.rows.length})`
                    : money(c.key) && c.key !== 'dailyRate' && c.key !== 'percent'
                      ? fmtMoney(total(c.key), { currency: false })
                      : ''}
                </Table.Th>
              ))}
            </Table.Tr>
          </Table.Tfoot>
        </Table>
      </ScrollArea>
    </Paper>
  );
}
