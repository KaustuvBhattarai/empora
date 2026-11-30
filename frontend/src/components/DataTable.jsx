import { Button, Checkbox, Group, Pagination, Paper, Popover, Select, Skeleton, Stack, Table, Text, UnstyledButton } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { IconChevronDown, IconChevronUp, IconColumns3, IconDownload, IconSelector } from '@tabler/icons-react';
import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { LIST_SEARCH } from '../lib/listKeys';
import { csvText, pageCount, pageOf, pagerLabels, rangeLabel, saveText, sortRows } from '../lib/table';
import { toast } from '../lib/toast';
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

const SIZES = [25, 50, 100];

/** A column's name in words, for the column chooser, the sort menu and the CSV header (null for an actions column). */
function nameOf(c) {
  if (c.label) return c.label;
  return typeof c.header === 'string' && c.header !== '' ? c.header : null;
}

const plainValue = (v) => (v === null || v === undefined || ['string', 'number', 'boolean'].includes(typeof v) ? v : '');

/** A cell as the CSV holds it: the column's `csv(row)`, else its sort value, else the row's field of the same key. */
function csvValue(c, r) {
  if (c.csv) return c.csv(r);
  if (c.sortValue) return plainValue(c.sortValue(r));
  return plainValue(r[c.key]);
}

/** The columns someone hid on this table, kept in this browser (`columnsId` names the table); until they choose, the
 *  `defaults` are off (the `defaultHidden` keys and the columns marked `defaultHidden`). */
function useHiddenColumns(id, defaults) {
  const key = id ? `hj-table-columns:${id}` : null;
  const [hidden, setHidden] = useState(() => {
    if (!key) return new Set();
    try {
      const raw = window.localStorage.getItem(key);
      if (raw === null) return new Set(defaults);
      const saved = JSON.parse(raw);
      return new Set(Array.isArray(saved) ? saved : defaults);
    } catch {
      return new Set(defaults);
    }
  });
  const update = (next) => {
    setHidden(next);
    if (!key) return;
    try {
      window.localStorage.setItem(key, JSON.stringify([...next]));
    } catch {
      /* storage blocked: the choice lasts for this visit */
    }
  };
  return [hidden, update];
}

/** "Columns": which columns to show. The first column (what the row is) always stays. */
function ColumnChooser({ columns, hidden, onChange, defaults: hiddenAtFirst }) {
  const choosable = columns.slice(1).filter((c) => nameOf(c) && c.hideable !== false);
  if (!choosable.length) return null;
  const off = choosable.filter((c) => hidden.has(c.key)).length;
  const defaults = choosable.filter((c) => hiddenAtFirst.includes(c.key)).map((c) => c.key);
  const asDefault = defaults.length === hidden.size && defaults.every((k) => hidden.has(k));
  return (
    <Popover position="bottom-end" shadow="md" trapFocus returnFocus withinPortal>
      <Popover.Target>
        <Button variant="default" size="compact-sm" leftSection={<IconColumns3 size={14} stroke={1.6} />}>
          {off ? `Columns (${choosable.length - off + 1} of ${choosable.length + 1})` : 'Columns'}
        </Button>
      </Popover.Target>
      <Popover.Dropdown role="dialog" aria-label="Columns to show">
        <Stack gap="xs">
          <Text size="sm" fw={600}>
            Columns to show
          </Text>
          {choosable.map((c) => (
            <Checkbox
              key={c.key}
              size="sm"
              label={nameOf(c)}
              checked={!hidden.has(c.key)}
              onChange={(e) => {
                const next = new Set(hidden);
                if (e.currentTarget.checked) next.delete(c.key);
                else next.add(c.key);
                onChange(next);
              }}
            />
          ))}
          {off ? (
            <Button variant="subtle" size="compact-sm" onClick={() => onChange(new Set())}>
              Show all columns
            </Button>
          ) : null}
          {defaults.length && !asDefault ? (
            <Button variant="subtle" size="compact-sm" onClick={() => onChange(new Set(defaults))}>
              Reset to default
            </Button>
          ) : null}
        </Stack>
      </Popover.Dropdown>
    </Popover>
  );
}

/** "1–50 of 6,029", rows per page and the page buttons. */
function Pager({ page, size, total, sizes, onChange, label }) {
  const id = useId();
  const pages = pageCount(total, size);
  const current = Math.min(page, pages);
  return (
    <Group justify="space-between" gap="sm" wrap="wrap">
      <Text size="sm" c="dimmed" className="num" aria-live="polite">
        {rangeLabel(current, size, total)}
      </Text>
      <Group gap="sm" wrap="wrap">
        <Group gap={6} wrap="nowrap">
          <Text component="label" htmlFor={id} size="sm" c="dimmed">
            Rows per page
          </Text>
          <Select
            id={id}
            size="xs"
            w={80}
            data={sizes.map(String)}
            value={String(size)}
            allowDeselect={false}
            onChange={(v) => v && onChange({ page: 1, pageSize: Number(v) })}
          />
        </Group>
        {pages > 1 ? (
          <nav aria-label={label ? `${label}: pages` : 'Pages'}>
            <Pagination
              size="sm"
              total={pages}
              value={current}
              withEdges={pages > 5}
              onChange={(p) => onChange({ page: p, pageSize: size })}
              {...pagerLabels(current)}
            />
          </nav>
        ) : null}
      </Group>
    </Group>
  );
}

/**
 * The data table (audit 03 TBL-1 to TBL-8; UX-008).
 *
 * Columns: `{ key, header, align?, width?, minWidth?, sticky?, render?, label?, hideOnMobile?, nowrap?, sortValue?,
 * sortable?, csv?, hideable?, defaultHidden? }`. A column without a header (an actions column) gets a hidden "Actions" header for screen readers.
 *
 * - Rows open with `rowHref(row)` (preferred: a real link, so it can open in a new tab) or `onRowClick(row)`.
 *   Either way they are reachable by keyboard (Tab, then Enter) and show a focus ring.
 * - Below 768 px rows become cards: the first column is the card's title, the rest are label/value pairs, and an
 *   actions column sits at the bottom. Nothing scrolls sideways on a phone.
 * - Headers wrap instead of being cut; badges and amounts keep their width. The first column (usually a name) keeps at
 *   least FIRST_MIN_WIDTH, so text that may break anywhere (an e-mail address) cannot squeeze it to one letter;
 *   `minWidth` sets another floor (0 for none). `nowrap` keeps a column's header and cells on one line.
 * - Sorting: a column with `sortValue(row)` sorts here when its header is clicked (`defaultSort` sets the first order);
 *   with `sort` and `onSortChange` the page sorts instead (on the server), and `sortable: true` marks its columns.
 *   The sorted header carries aria-sort; on a phone a "Sort by" menu does the same.
 * - Paging: `pageSize` pages the rows here; `pagination: { page, pageSize, total, onChange }` shows the server's pages.
 * - `columnsId` adds a "Columns" chooser, remembered in this browser (`defaultHidden`: column keys hidden until
 *   someone chooses, as are the columns marked `defaultHidden`).
 *   `exportCsv: { filename }` adds "Download CSV" of every row in the current order and the shown columns (`csv(row)`
 *   or the sort value); `exportCsv.onExport(shownKeys)` lets the server write it instead.
 */
const FIRST_MIN_WIDTH = 160;
const minWidthOf = (c, i) => c.minWidth ?? (i === 0 ? FIRST_MIN_WIDTH : undefined);

export function DataTable({
  columns: allColumns,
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
  sort,
  onSortChange,
  defaultSort,
  pagination,
  pageSize,
  pageSizes = SIZES,
  columnsId,
  defaultHidden,
  exportCsv,
}) {
  const phone = useMediaQuery('(max-width: 48em)', false, { getInitialValueInEffect: false });
  const navigate = useNavigate();
  const scrollRef = useRef(null);
  const topRef = useRef(null);
  const hiddenAtFirst = [...(defaultHidden ?? []), ...allColumns.filter((c) => c.defaultHidden).map((c) => c.key)];
  const [hidden, setHidden] = useHiddenColumns(columnsId, hiddenAtFirst);
  const columns = columnsId ? allColumns.filter((c, i) => i === 0 || !hidden.has(c.key)) : allColumns;

  const controlled = typeof onSortChange === 'function';
  const [ownSort, setOwnSort] = useState(defaultSort ?? null);
  const sortState = controlled ? (sort ?? null) : ownSort;
  const canSort = (c) => nameOf(c) !== null && (controlled ? !!(c.sortable || c.sortValue) : !!c.sortValue);
  const ordered = useMemo(() => {
    const col = !controlled && sortState ? allColumns.find((c) => c.key === sortState.key) : null;
    return col?.sortValue ? sortRows(rows, col.sortValue, sortState.dir) : rows;
  }, [rows, controlled, sortState?.key, sortState?.dir]); // eslint-disable-line react-hooks/exhaustive-deps

  const [ownPage, setOwnPage] = useState(1);
  const [ownSize, setOwnSize] = useState(pageSize ?? SIZES[1]);
  useEffect(() => setOwnPage(1), [rows.length]);
  const server = !!pagination;
  const clientPaged = !server && !!pageSize && ordered.length > ownSize;
  const pagerShown = server ? pagination.total > pageSizes[0] || pagination.page > 1 : !!pageSize && ordered.length > pageSizes[0];
  const shown = clientPaged ? pageOf(ordered, ownPage, ownSize) : ordered;

  const overflows = useOverflows(scrollRef, `${phone}:${loading}:${shown.length}:${!!error}:${columns.length}`);
  const [exporting, setExporting] = useState(false);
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

  const setSort = (next) => {
    if (controlled) onSortChange(next);
    else setOwnSort(next);
    setOwnPage(1);
  };
  const toggleSort = (c) =>
    setSort({ key: c.key, dir: sortState?.key === c.key ? (sortState.dir === 'asc' ? 'desc' : 'asc') : (c.sortFirst ?? 'asc') });
  const sortedName = sortState ? nameOf(allColumns.find((c) => c.key === sortState.key) ?? {}) : null;
  const sortNote = sortedName ? `Sorted by ${sortedName}, ${sortState.dir === 'asc' ? 'ascending' : 'descending'}` : '';

  const turnPage = ({ page, pageSize: size }) => {
    if (server) pagination.onChange({ page, pageSize: size });
    else {
      setOwnSize(size);
      setOwnPage(page);
    }
    const top = topRef.current?.getBoundingClientRect().top;
    if (top !== undefined && top < 0) topRef.current.scrollIntoView({ block: 'start' });
    if (scrollRef.current) scrollRef.current.scrollTop = 0;
  };

  const runExport = async () => {
    if (exportCsv.onExport) {
      setExporting(true);
      try {
        await exportCsv.onExport(columns.map((c) => c.key));
      } catch (e) {
        toast.err(e, 'Not downloaded');
      } finally {
        setExporting(false);
      }
      return;
    }
    const cols = columns.filter((c) => nameOf(c) !== null && c.csv !== false);
    saveText(
      `${exportCsv.filename ?? 'table'}.csv`,
      csvText(
        cols.map(nameOf),
        ordered.map((r) => cols.map((c) => csvValue(c, r))),
      ),
    );
  };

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
            } else if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && !e.altKey && !e.ctrlKey && !e.metaKey) {
              // Row to row with the arrows (UX-016); up from the first row goes back to the list's search.
              const all = Array.from(e.currentTarget.parentElement?.querySelectorAll(':scope > [data-clickable]') ?? []);
              const i = all.indexOf(e.currentTarget);
              const next = e.key === 'ArrowDown' ? all[i + 1] : i === 0 ? document.querySelector(LIST_SEARCH) : all[i - 1];
              if (next instanceof HTMLElement) {
                e.preventDefault();
                next.focus();
              }
            }
          },
        }
      : {};
  const headerOf = (c) => (c.header === '' || c.header === null || c.header === undefined ? null : c.header);
  const cell = (c, r) => (c.render ? c.render(r) : String(r[c.key] ?? ''));
  const selectAllLabel = clientPaged || server ? `Select all ${rows.length} rows` : 'Select all';

  const tools =
    columnsId || exportCsv ? (
      <Group justify="flex-end" gap="xs" wrap="wrap">
        {columnsId ? <ColumnChooser columns={allColumns} hidden={hidden} onChange={setHidden} defaults={hiddenAtFirst} /> : null}
        {exportCsv ? (
          <Button
            variant="default"
            size="compact-sm"
            leftSection={<IconDownload size={14} stroke={1.6} />}
            loading={exporting}
            onClick={() => void runExport()}
          >
            Download CSV
          </Button>
        ) : null}
      </Group>
    ) : null;
  const pager = pagerShown ? (
    <Pager
      page={server ? pagination.page : ownPage}
      size={server ? pagination.pageSize : ownSize}
      total={server ? pagination.total : ordered.length}
      sizes={pageSizes}
      onChange={turnPage}
      label={caption}
    />
  ) : null;
  // Whether the table sits in a frame with its tools depends only on the props, so the frame never appears or goes away
  // under someone's focus (a header button keeps focus after a sort).
  const framed = !!(columnsId || exportCsv || pagination || pageSize || allColumns.some(canSort));
  const frame = (table) => (
    <Stack gap="xs" ref={topRef}>
      {tools}
      <div className="hj-visually-hidden" aria-live="polite">
        {sortNote}
      </div>
      {table}
      {pager}
    </Stack>
  );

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
    const sortOptions = allColumns.filter(canSort).flatMap((c) => [
      { value: `${c.key}:asc`, label: `${nameOf(c)}, ascending` },
      { value: `${c.key}:desc`, label: `${nameOf(c)}, descending` },
    ]);
    const cards = (
      <div>
        {sortOptions.length ? (
          <Select
            size="sm"
            mb="xs"
            label="Sort by"
            placeholder="As listed"
            data={sortOptions}
            value={sortState ? `${sortState.key}:${sortState.dir}` : null}
            allowDeselect={false}
            onChange={(v) => {
              if (!v) return;
              const [key, dir] = v.split(':');
              setSort({ key, dir });
            }}
          />
        ) : null}
        {bar ? (
          <Paper withBorder radius="lg" mb="xs" style={{ overflow: 'hidden' }}>
            {bar}
          </Paper>
        ) : null}
        {selectable ? (
          <Checkbox
            mb="xs"
            label={selectAllLabel}
            checked={allSelected}
            indeterminate={!allSelected && sel.size > 0}
            onChange={toggleAll}
          />
        ) : null}
        {/* List and listitem: roles that may carry the names given here; a plain div's names are ignored. */}
        <div className="hj-cards" role="list" aria-busy={loading || undefined} aria-label={caption}>
          {loading && rows.length === 0
            ? [0, 1, 2].map((i) => <Skeleton key={i} height={84} radius="lg" />)
            : shown.map((r) => {
                const k = rowKey(r);
                const title = first ? cell(first, r) : null;
                return (
                  <div
                    key={k}
                    className="hj-card-row"
                    role="listitem"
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
    return framed ? frame(cards) : cards;
  }

  const table = (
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
                    aria-label={selectAllLabel}
                    checked={allSelected}
                    indeterminate={!allSelected && sel.size > 0}
                    onChange={toggleAll}
                  />
                </Table.Th>
              ) : null}
              {columns.map((c, i) => {
                const active = sortState?.key === c.key;
                return (
                  <Table.Th
                    key={c.key}
                    className={c.sticky ? 'hj-sticky' : undefined}
                    aria-sort={active && canSort(c) ? (sortState.dir === 'asc' ? 'ascending' : 'descending') : undefined}
                    style={{
                      textAlign: c.align ?? 'left',
                      width: c.width,
                      minWidth: minWidthOf(c, i),
                      whiteSpace: c.nowrap ? 'nowrap' : undefined,
                      position: c.sticky ? 'sticky' : undefined,
                      left: c.sticky ? 0 : undefined,
                      zIndex: c.sticky ? 3 : undefined,
                    }}
                  >
                    {canSort(c) ? (
                      <UnstyledButton
                        className="hj-sort"
                        data-active={active || undefined}
                        data-end={c.align === 'right' || undefined}
                        onClick={() => toggleSort(c)}
                      >
                        <span>{headerOf(c)}</span>
                        {active ? (
                          sortState.dir === 'asc' ? (
                            <IconChevronUp size={13} stroke={2} aria-hidden />
                          ) : (
                            <IconChevronDown size={13} stroke={2} aria-hidden />
                          )
                        ) : (
                          <IconSelector size={13} stroke={1.6} aria-hidden className="hj-sort-idle" />
                        )}
                      </UnstyledButton>
                    ) : (
                      (headerOf(c) ?? <span className="hj-visually-hidden">{c.label ?? 'Actions'}</span>)
                    )}
                  </Table.Th>
                );
              })}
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
              : shown.map((r) => {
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
                            minWidth: minWidthOf(c, i),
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
  return framed ? frame(table) : table;
}
