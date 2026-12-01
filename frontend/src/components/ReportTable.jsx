import { Text } from '@mantine/core';
import { useMemo } from 'react';
import { humanize } from '../lib/approvals';
import { dualDate, fmtDateShort, fmtTime } from '../lib/format';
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

/** A report date: the Bikram Sambat day, with the AD day muted underneath (RigoHR shows both). */
function DualDateCell({ iso }) {
  const d = dualDate(iso);
  return (
    <div style={{ whiteSpace: 'nowrap' }}>
      <div>{d.bsLong}</div>
      <Text size="xs" c="dimmed">
        {d.ad}
      </Text>
    </div>
  );
}

const CHECK_GAPS = new Set(['Missing', 'Expired']);

/** The record a report row is about (rows of people carry a hidden employee_id), or null. */
export const employeeHref = (r) => (r?.employee_id ? `/employees/${r.employee_id}` : null);

/** Show one report cell: dates in Bikram Sambat over AD, yes/no as words, statuses and codes as words, numbers right-aligned. */
export function reportCell(type, v) {
  if (v === null || v === undefined || v === '') return '—';
  if (type === 'status') return <StatusBadge status={String(v)} />;
  // A checklist cell (record and document checklists): what is missing or expired is a warning dot and the word;
  // what is there is plain text.
  if (type === 'check') return CHECK_GAPS.has(v) ? <StatusBadge label={String(v)} tone="warning" /> : String(v);
  if (type === 'list') return listText(v);
  if (type === 'code') return humanize(v);
  if (type === 'date') return <DualDateCell iso={String(v)} />;
  if (type === 'time') return fmtTime(String(v));
  if (type === 'datetime') return `${fmtDateShort(String(v))}, ${fmtTime(String(v))}`;
  // Plain words, not a coloured pill (the design language keeps colour for status).
  if (type === 'bool') return v ? 'Yes' : 'No';
  return String(v);
}

/** What a report column sorts by: numbers by value, codes and lists by their words, dates and times as sent (ISO). */
export function sortValueOf(type, v) {
  if (v === null || v === undefined || v === '') return null;
  if (type === 'number') {
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }
  if (type === 'list') return listText(v);
  if (type === 'code' || type === 'status') return humanize(String(v));
  if (type === 'bool') return v ? 1 : 0;
  return typeof v === 'object' ? JSON.stringify(v) : v;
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

/**
 * A `{ columns, rows }` report rendered on screen: every column sorts with a click on its header, and a long report
 * shows 50 rows a page (UX-008: a register of 6,000 people was one 6,000-row table). The CSV comes from the server.
 */
export function ReportTable({ columns, rows, loading, emptyTitle, maxHeight = 520, caption, selection, rowAction }) {
  const numbered = useMemo(() => rows.map((r, i) => ({ ...r, __i: i })), [rows]);
  // Rows about people open the person's record (a link: Tab and Enter work, and it opens in a new tab).
  const linked = rows.length > 0 && rows.every((r) => r.employee_id);
  const cols = columns.map((c) => ({
    key: c.key,
    header: c.header,
    align: c.type === 'number' ? 'right' : 'left',
    // A name never shrinks to a few letters beside many number columns.
    ...(/^(name|employee|full_name|employee_name)$/i.test(c.key) ? { minWidth: 160 } : {}),
    render: (r) => reportCell(columnType(c), r[c.key]),
    sortValue: (r) => sortValueOf(columnType(c), r[c.key]),
  }));
  return (
    <DataTable
      // `rowAction(row)`: a button at the end of each row (Remind); `selection`: rows picked by employee for a bulk
      // action ({ selected, onSelect, bulkBar }).
      columns={rowAction ? [...cols, { key: '__action', header: '', align: 'right', render: rowAction }] : cols}
      rows={numbered}
      rowKey={selection ? (r) => r.employee_id ?? String(r.__i) : (r) => String(r.__i)}
      {...(selection ? { selectable: true, selected: selection.selected, onSelect: selection.onSelect, bulkBar: selection.bulkBar } : {})}
      rowHref={linked ? employeeHref : undefined}
      rowLabel={linked ? (r) => `Open the record of ${r.name ?? r.employee ?? r.emp_code ?? 'this employee'}` : undefined}
      pageSize={50}
      caption={caption}
      loading={!!loading}
      emptyTitle={emptyTitle ?? 'Nothing matches these filters.'}
      maxHeight={maxHeight}
    />
  );
}
