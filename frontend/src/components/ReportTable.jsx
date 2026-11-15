import { Badge } from '@mantine/core';
import { fmtDate, fmtDateShort, fmtTime } from '../lib/format';
import { DataTable } from './DataTable';

/** Show one report cell: dates in Bikram Sambat, yes/no as badges, numbers right-aligned. */
export function reportCell(type, v) {
  if (v === null || v === undefined || v === '') return '—';
  if (type === 'date') return fmtDate(String(v));
  if (type === 'time') return fmtTime(String(v));
  if (type === 'datetime') return `${fmtDateShort(String(v))}, ${fmtTime(String(v))}`;
  if (type === 'bool')
    return (
      <Badge size="sm" variant="light" color={v ? 'teal' : 'gray'}>
        {v ? 'Yes' : 'No'}
      </Badge>
    );
  return String(v);
}

/** A column's type when the report does not say: a day (`local_date`) in BS, an instant (`…_at`) as BS date and time. */
export function columnType(c) {
  if (c.type) return c.type;
  if (c.key === 'local_date') return 'date';
  if (/_at$/.test(c.key)) return 'datetime';
  return undefined;
}

/** A `{ columns, rows }` report rendered on screen. */
export function ReportTable({ columns, rows, loading, emptyTitle, maxHeight = 520 }) {
  return (
    <DataTable
      columns={columns.map((c) => ({
        key: c.key,
        header: c.header,
        align: c.type === 'number' ? 'right' : 'left',
        render: (r) => reportCell(columnType(c), r[c.key]),
      }))}
      rows={rows.map((r, i) => ({ ...r, __i: i }))}
      rowKey={(r) => String(r.__i)}
      loading={!!loading}
      emptyTitle={emptyTitle ?? 'Nothing matches these filters.'}
      maxHeight={maxHeight}
    />
  );
}
