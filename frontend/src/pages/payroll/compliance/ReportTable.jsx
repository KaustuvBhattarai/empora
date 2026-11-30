import { Paper, ScrollArea, Table } from '@mantine/core';
import { EmptyState } from '../../../components/EmptyState';
import { fmtMoney } from '../../../lib/format';
import { MONEY_KEYS } from '../../../lib/payrollReports';

// Rates, not amounts: no total.
const NO_TOTAL = new Set(['dailyRate', 'percent', 'salary']);
// Day counts: right-aligned, as typed (12, 12.5), a blank as a dash.
const DAY_KEYS = new Set(['balanceDays', 'yearEndDays', 'exitDays', 'leaveDays', 'encashedDays']);
const fmtDays = (v) => (v === '' || v === null || v === undefined ? '—' : String(Number(v)));

/** A report table: money columns (a column the API marks `money`, or a known money key) right-aligned and totalled in
 * a Grand Total row, from the API's `grandTotal` when it sends one; the first column stays in place while the table
 * scrolls sideways. `dash` shows a zero amount as "–" (Rigo's sheets do); `blank` shows for an empty money cell (a
 * dash where the figure does not apply); `onRow` opens a row. */
export function ReportTable({ result, empty, dash = false, blank, onRow }) {
  if (!result) return null;
  if (!result.rows.length) return <EmptyState compact title={empty} />;
  const cols = result.columns.filter((c) => c.key !== 'employeeId');
  const moneyKeys = new Set(cols.filter((c) => c.money || MONEY_KEYS.test(c.key)).map((c) => c.key));
  const money = (k) => moneyKeys.has(k);
  const right = (k) => money(k) || DAY_KEYS.has(k);
  const total = (k) => result.grandTotal?.[k] ?? result.rows.reduce((a, r) => a + Number(r[k] || 0), 0);
  const sticky = (i) =>
    i === 0 ? { position: 'sticky', left: 0, zIndex: 1, background: 'var(--mantine-color-body)', whiteSpace: 'nowrap' } : {};
  const cell = (c, v) => {
    if (DAY_KEYS.has(c.key)) return fmtDays(v);
    if (!money(c.key)) return v;
    if (v === '' || v === null || v === undefined) return blank ?? v;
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
                <Table.Th key={c.key} style={{ textAlign: right(c.key) ? 'right' : 'left', whiteSpace: 'nowrap', ...sticky(i) }}>
                  {c.header}
                </Table.Th>
              ))}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {result.rows.map((r, n) => (
              <Table.Tr key={n} onClick={onRow ? () => onRow(r) : undefined} style={onRow ? { cursor: 'pointer' } : undefined}>
                {cols.map((c, i) => (
                  <Table.Td key={c.key} ta={right(c.key) ? 'right' : 'left'} className={right(c.key) ? 'num' : undefined} style={sticky(i)}>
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
                    : money(c.key) && !NO_TOTAL.has(c.key)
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
