import { Checkbox, Group, Paper, Skeleton, Table, Text } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { EmptyState } from './EmptyState';
import { ErrorState } from './feedback';

const INTERACTIVE = 'a, button, input, select, textarea, label, [role="button"], [role="checkbox"], [role="menuitem"], [role="switch"]';

/** A click that started on a control inside the row (a button, a link, a menu in a portal) is that control's. */
function fromControl(e) {
  const el = e.target instanceof Element ? e.target.closest(INTERACTIVE) : null;
  return !!el && el !== e.currentTarget;
}

/** Whether a scroll container is wider than its box, so it can take keyboard focus (audit 03 TBL-8). */
function useOverflows(ref, watch) {
  const [overflows, setOverflows] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === 'undefined') return undefined;
    const check = () => setOverflows(el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1);
    check();
    const ro = new ResizeObserver(check);
    ro.observe(el);
    if (el.firstElementChild) ro.observe(el.firstElementChild);
    return () => ro.disconnect();
  }, [ref, watch]);
  return overflows;
}

/**
 * The data table (audit 03 TBL-1 to TBL-8).
 *
 * Columns: `{ key, header, align?, width?, sticky?, render?, label?, hideOnMobile?, nowrap? }`. A column without a
 * header (an actions column) gets a hidden "Actions" header for screen readers.
 *
 * - Rows open with `rowHref(row)` (preferred: a real link, so it can open in a new tab) or `onRowClick(row)`.
 *   Either way they are reachable by keyboard (Tab, then Enter) and show a focus ring.
 * - Below 768 px rows become cards: the first column is the card's title, the rest are label/value pairs, and an
 *   actions column sits at the bottom. Nothing scrolls sideways on a phone.
 * - Headers wrap instead of being cut; badges and amounts keep their width.
 */
export function DataTable({
  columns,
  rows,
  rowKey,
  loading,
  error,
  onRetry,
  emptyTitle,
  emptyHint,
  emptyAction,
  selectable,
  selected,
  onSelect,
  bulkBar,
  onRowClick,
  rowHref,
  rowLabel,
  maxHeight,
  highlight,
  caption,
  minWidth,
}) {
  const phone = useMediaQuery('(max-width: 48em)', false, { getInitialValueInEffect: false });
  const navigate = useNavigate();
  const scrollRef = useRef(null);
  const overflows = useOverflows(scrollRef, `${phone}:${loading}:${rows.length}:${!!error}`);
  const sel = selected ?? new Set();
  const allKeys = rows.map(rowKey);
  const allSelected = allKeys.length > 0 && allKeys.every((k) => sel.has(k));
  const toggleAll = () => onSelect?.(allSelected ? new Set() : new Set(allKeys));
  const toggle = (k) => {
    const n = new Set(sel);
    if (n.has(k)) n.delete(k);
    else n.add(k);
    onSelect?.(n);
  };

  if (error) return <ErrorState error={error} title="This list could not be loaded" onRetry={onRetry} />;
  if (!loading && rows.length === 0)
    return (
      <EmptyState
        title={emptyTitle ?? 'Nothing here yet.'}
        {...(emptyHint !== undefined ? { hint: emptyHint } : {})}
        {...(emptyAction ? { action: emptyAction } : {})}
      />
    );

  const clickable = !!(onRowClick || rowHref);
  const open = (r, e) => {
    if (rowHref) {
      const to = rowHref(r);
      if (e && (e.metaKey || e.ctrlKey)) window.open(to, '_blank', 'noopener');
      else navigate(to);
    } else onRowClick?.(r);
  };
  const rowProps = (r) =>
    clickable
      ? {
          tabIndex: 0,
          'data-clickable': true,
          'aria-label': rowLabel ? rowLabel(r) : undefined,
          onClick: (e) => {
            if (!fromControl(e)) open(r, e);
          },
          onKeyDown: (e) => {
            if (e.target !== e.currentTarget) return;
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              open(r, e);
            }
          },
        }
      : {};
  const headerOf = (c) => (c.header === '' || c.header === null || c.header === undefined ? null : c.header);
  const cell = (c, r) => (c.render ? c.render(r) : String(r[c.key] ?? ''));

  const bar =
    selectable && sel.size > 0 ? (
      <Group
        p="xs"
        px="sm"
        bg="var(--hj-selected)"
        justify="space-between"
        wrap="wrap"
        style={{ borderBottom: '1px solid var(--hj-line)' }}
      >
        <Text size="sm" fw={500}>
          {sel.size} selected
        </Text>
        <Group gap="xs">{bulkBar}</Group>
      </Group>
    ) : null;

  if (phone) {
    const [first, ...rest] = columns;
    const actions = rest.filter((c) => headerOf(c) === null && !c.hideOnMobile);
    const fields = rest.filter((c) => headerOf(c) !== null && !c.hideOnMobile);
    return (
      <div>
        {bar ? (
          <Paper withBorder radius="lg" mb="xs" style={{ overflow: 'hidden' }}>
            {bar}
          </Paper>
        ) : null}
        {selectable ? (
          <Checkbox mb="xs" label="Select all" checked={allSelected} indeterminate={!allSelected && sel.size > 0} onChange={toggleAll} />
        ) : null}
        <div className="hj-cards" aria-busy={loading || undefined} aria-label={caption}>
          {loading && rows.length === 0
            ? [0, 1, 2].map((i) => <Skeleton key={i} height={84} radius="lg" />)
            : rows.map((r) => {
                const k = rowKey(r);
                const title = first ? cell(first, r) : null;
                return (
                  <div
                    key={k}
                    className="hj-card-row"
                    data-selected={sel.has(k) || undefined}
                    style={highlight?.(r) ? { background: 'var(--mantine-color-orange-light)' } : undefined}
                    {...rowProps(r)}
                  >
                    <Group justify="space-between" align="flex-start" wrap="nowrap" gap="sm">
                      <div style={{ minWidth: 0, flex: 1, fontWeight: 600 }}>
                        {rowHref && first ? (
                          <Link to={rowHref(r)} style={{ color: 'inherit', textDecoration: 'none' }} tabIndex={-1}>
                            {title}
                          </Link>
                        ) : (
                          title
                        )}
                      </div>
                      {selectable ? <Checkbox aria-label="Select row" checked={sel.has(k)} onChange={() => toggle(k)} /> : null}
                    </Group>
                    {fields.length ? (
                      <dl className="hj-card-fields">
                        {fields.map((c) => (
                          <div key={c.key} style={{ display: 'contents' }}>
                            <dt>{c.label ?? headerOf(c)}</dt>
                            <dd>{cell(c, r)}</dd>
                          </div>
                        ))}
                      </dl>
                    ) : null}
                    {actions.length ? (
                      <Group gap="xs" mt="sm" justify="flex-end" wrap="wrap">
                        {actions.map((c) => (
                          <div key={c.key}>{cell(c, r)}</div>
                        ))}
                      </Group>
                    ) : null}
                  </div>
                );
              })}
        </div>
      </div>
    );
  }

  return (
    <Paper withBorder radius="lg" style={{ overflow: 'hidden' }}>
      {bar}
      <div
        ref={scrollRef}
        style={{ overflow: 'auto', maxHeight }}
        tabIndex={overflows ? 0 : undefined}
        role={overflows ? 'region' : undefined}
        aria-label={overflows ? (caption ?? 'Table, scrolls') : undefined}
      >
        <Table stickyHeader striped={false} withRowBorders miw={minWidth} aria-busy={loading || undefined}>
          {caption ? <caption className="hj-visually-hidden">{caption}</caption> : null}
          <Table.Thead>
            <Table.Tr>
              {selectable ? (
                <Table.Th w={44}>
                  <Checkbox
                    aria-label="Select all"
                    checked={allSelected}
                    indeterminate={!allSelected && sel.size > 0}
                    onChange={toggleAll}
                  />
                </Table.Th>
              ) : null}
              {columns.map((c) => (
                <Table.Th
                  key={c.key}
                  className={c.sticky ? 'hj-sticky' : undefined}
                  style={{
                    textAlign: c.align ?? 'left',
                    width: c.width,
                    position: c.sticky ? 'sticky' : undefined,
                    left: c.sticky ? 0 : undefined,
                    zIndex: c.sticky ? 3 : undefined,
                  }}
                >
                  {headerOf(c) ?? <span className="hj-visually-hidden">{c.label ?? 'Actions'}</span>}
                </Table.Th>
              ))}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {loading && rows.length === 0
              ? [0, 1, 2, 3].map((i) => (
                  <Table.Tr key={`sk${i}`}>
                    {selectable ? <Table.Td /> : null}
                    {columns.map((c) => (
                      <Table.Td key={c.key}>
                        <Skeleton
                          height={14}
                          radius="sm"
                          width={c.align === 'right' ? '60%' : '80%'}
                          ml={c.align === 'right' ? 'auto' : 0}
                        />
                      </Table.Td>
                    ))}
                  </Table.Tr>
                ))
              : rows.map((r) => {
                  const k = rowKey(r);
                  return (
                    <Table.Tr
                      key={k}
                      className="hj-table-row"
                      {...rowProps(r)}
                      data-selected={sel.has(k) || undefined}
                      style={highlight?.(r) ? { background: 'var(--mantine-color-orange-light)' } : undefined}
                    >
                      {selectable ? (
                        <Table.Td>
                          <Checkbox aria-label="Select row" checked={sel.has(k)} onChange={() => toggle(k)} />
                        </Table.Td>
                      ) : null}
                      {columns.map((c, i) => (
                        <Table.Td
                          key={c.key}
                          className={c.sticky ? 'hj-sticky' : undefined}
                          style={{
                            textAlign: c.align ?? 'left',
                            whiteSpace: c.nowrap ? 'nowrap' : undefined,
                            position: c.sticky ? 'sticky' : undefined,
                            left: c.sticky ? 0 : undefined,
                            zIndex: c.sticky ? 1 : undefined,
                          }}
                        >
                          {i === 0 && rowHref ? (
                            <Link to={rowHref(r)} className="hj-row-link" tabIndex={-1}>
                              {cell(c, r)}
                            </Link>
                          ) : (
                            cell(c, r)
                          )}
                        </Table.Td>
                      ))}
                    </Table.Tr>
                  );
                })}
          </Table.Tbody>
        </Table>
      </div>
    </Paper>
  );
}
