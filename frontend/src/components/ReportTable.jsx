import { Badge } from '@mantine/core';
import { humanize } from '../lib/approvals';
import { fmtDate, fmtDateShort, fmtTime } from '../lib/format';
import { DataTable } from './DataTable';
import { StatusBadge } from './StatusBadge';

/**
 * The words of a list cell. Reports send lists (attendance flags) as a JSON array so the CSV keeps one cell; on screen
 * they read as words: `["late","early_out"]` becomes "Late, Early out", and an empty list a dash.
 */
export function listText(v) {
  let items = v;
  if (typeof v === 'string') {
    try {
      items = JSON.parse(v);
    } catch {
      return v;
    }
  }
  if (!Array.isArray(items)) return String(v);
  return items.length ? items.map((x) => humanize(x)).join(', ') : '—';
}

/** Show one report cell: dates in Bikram Sambat, yes/no as badges, statuses and codes as words, numbers right-aligned. */
export function reportCell(type, v) {
  if (v === null || v === undefined || v === '') return '—';
  if (type === 'status') return <StatusBadge status={String(v)} />;
  if (type === 'list') return listText(v);
  if (type === 'code') return humanize(v);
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

/**
 * A column's type when the report does not say: a day (`local_date`) in BS, an instant (`…_at`) as BS date and time,
 * a status code as a status badge, attendance flags as words and a day type (`weekly_off`) as words.
 */
export function columnType(c) {
  if (c.type) return c.type;
  if (c.key === 'local_date') return 'date';
  if (/_at$/.test(c.key)) return 'datetime';
  if (c.key === 'status') return 'status';
  if (c.key === 'flags') return 'list';
  if (c.key === 'day_type') return 'code';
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
