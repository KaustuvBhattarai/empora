import {
  ActionIcon,
  Badge,
  Button,
  Grid,
  Group,
  Loader,
  Menu,
  Modal,
  MultiSelect,
  Paper,
  SegmentedControl,
  Select,
  Stack,
  Switch,
  Text,
  TextInput,
  Textarea,
} from '@mantine/core';
import {
  IconDeviceFloppy,
  IconDots,
  IconDownload,
  IconFilter,
  IconPlayerPlay,
  IconPlus,
  IconShare,
  IconTrash,
  IconX,
} from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { catalog } from '../../api/catalog';
import { DateField } from '../../components/BsDatePicker';
import { EmptyState } from '../../components/EmptyState';
import { PageHeader } from '../../components/PageHeader';
import { ReportTable } from '../../components/ReportTable';
import { todayNpt } from '../../lib/format';
import { STARTERS, starterDefinition } from '../../lib/reportStarters';
import { toast } from '../../lib/toast';
import { groupedColumns } from './reportColumns';
import { OP_LABEL, opsFor, valueControl, valueForOp } from './reportFilters';
import { presetByKey } from './reportPresets';
import { SCOPES, VIEW_BY, everyoneText, scopeHeader, scopeOf, windowOf } from './reportScope';
import { MEASURES, withSummary } from './reportSummary';
import { SummaryResult } from './SummaryResult';

const DATE_OP_LABEL = { eq: 'is on', gt: 'is after', gte: 'is on or after', lt: 'is before', lte: 'is on or before' };

// Current people on today, as RigoHR's HR Master opens (Scope Active, Report Date today).
// Placement periods and Transfers also take a window (Shrawan 1 to the report date) and a view by (Branch).
const blank = (ds) => ({
  dataset: ds.key,
  columns: ds.defaultColumns,
  filters: [],
  sort: null,
  scope: 'current',
  asOf: null,
  ...(ds.window ? { window: null, by: 'branch' } : {}),
});

/** Reports → Build a report: pick a dataset, columns, filters and a sort; preview 100 rows; export or save it. */
export default function ReportBuilderPage() {
  const [datasets, setDatasets] = useState(null);
  const [def, setDef] = useState(null);
  const [result, setResult] = useState(null);
  const [running, setRunning] = useState(false);
  const [saved, setSaved] = useState([]);
  const [current, setCurrent] = useState(null);
  const [saveOpen, setSaveOpen] = useState(false);
  // A starting report (?start=pay-master: Payroll > Salary assignments links here) or a starter view named after a
  // RigoHR report (?preset=joining-records): filled in and run at once.
  const [params] = useSearchParams();
  const start = params.get('start');
  const starter = presetByKey(params.get('preset'));

  const loadSaved = () =>
    catalog
      .saved()
      .then((r) => setSaved(r.reports))
      .catch(() => undefined);
  useEffect(() => {
    catalog
      .datasets()
      .then((r) => {
        setDatasets(r.datasets);
        const preset = starter?.definition(todayNpt());
        const first =
          (preset && r.datasets.some((d) => d.key === preset.dataset) ? preset : null) ??
          starterDefinition(
            STARTERS.find((s) => s.key === start),
            r.datasets,
          );
        if (first) {
          setDef(first);
          void run(first);
        } else if (r.datasets[0]) setDef(blank(r.datasets[0]));
      })
      .catch((e) => toast.err(e, 'Could not load the report builder'));
    void loadSaved();
    // Once, on opening: a starter or preset in the address fills the first definition only.
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const ds = useMemo(() => datasets?.find((d) => d.key === def?.dataset) ?? null, [datasets, def?.dataset]);
  // Grouped as RigoHR's customizer groups them (Who, Job, Placement, IDs on file, Contact, addresses, Personal).
  const colOptions = useMemo(() => groupedColumns(ds?.columns), [ds]);
  const colMeta = (k) => ds?.columns.find((c) => c.key === k) ?? null;
  const numberOptions = useMemo(() => groupedColumns(ds?.columns.filter((c) => c.type === 'number')), [ds]);
  // What a summary counts: people in the employee master, rows elsewhere (qualifications, family members...).
  const noun = def?.dataset === 'employees' ? 'people' : 'rows';
  const summarise = (patch) => setDef((d) => (d ? withSummary(d, patch) : d));
  const csvName = () => `${(current?.name ?? ds?.label ?? 'report').replace(/[^a-zA-Z0-9 _-]/g, '')}.csv`;
  // Pick lists of the filtered columns (RigoHR's filter dropdowns), loaded once per column.
  const [picks, setPicks] = useState({});
  const pickKey = (col) => `${def?.dataset}:${col}`;
  const wanted = (def?.filters ?? []).map((f) => f.column).filter((k) => colMeta(k)?.options && !(pickKey(k) in picks));
  useEffect(() => {
    for (const col of new Set(wanted)) {
      const k = pickKey(col);
      setPicks((p) => ({ ...p, [k]: null }));
      catalog
        .options(def.dataset, col)
        .then((r) => setPicks((p) => ({ ...p, [k]: r.values })))
        .catch(() => setPicks((p) => ({ ...p, [k]: [] })));
    }
  }, [wanted.join('|')]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (d = def) => {
    if (!d) return;
    setRunning(true);
    try {
      setResult({ ...(await catalog.run(d)), def: d });
    } catch (e) {
      toast.err(e, 'Could not run the report');
    } finally {
      setRunning(false);
    }
  };

  const open = (s) => {
    setCurrent(s);
    setDef(s.definition);
    void run(s.definition);
  };
  const update = (patch) => setDef((d) => (d ? { ...d, ...patch } : d));
  const setFilter = (i, f) => update({ filters: (def?.filters ?? []).flatMap((x, j) => (j === i ? (f ? [f] : []) : [x])) });

  if (!datasets || !def || !ds)
    return (
      <Group justify="center" py="xl">
        <Loader size="sm" />
      </Group>
    );
  return (
    <Stack gap="md">
      <PageHeader
        title="Build a report"
        subtitle="Make your own list from employee records. Pick what to show, narrow it down, then download it or save it to run again."
        actions={
          <>
            <Button
              variant="default"
              leftSection={<IconDownload size={16} stroke={1.6} />}
              onClick={() => catalog.runCsv(def, csvName()).catch((e) => toast.err(e, 'Export failed'))}
            >
              Export CSV
            </Button>
            <Button variant="default" leftSection={<IconDeviceFloppy size={16} stroke={1.6} />} onClick={() => setSaveOpen(true)}>
              {current?.mine ? 'Save changes' : 'Save'}
            </Button>
            <Button leftSection={<IconPlayerPlay size={16} stroke={1.6} />} onClick={() => void run()} loading={running}>
              Run
            </Button>
          </>
        }
      />
      <Grid gap="lg">
        <Grid.Col span={{ base: 12, md: 4 }}>
          <Stack gap="md">
            <Paper withBorder p="md">
              <Stack gap="sm">
                <Select
                  label="Data"
                  data={datasets.map((d) => ({ value: d.key, label: d.label }))}
                  value={def.dataset}
                  allowDeselect={false}
                  onChange={(v) => {
                    const n = datasets.find((d) => d.key === v);
                    if (n) {
                      setDef(blank(n));
                      setCurrent(null);
                      setResult(null);
                    }
                  }}
                  description={ds.description}
                />
                <MultiSelect
                  label="Columns"
                  data={colOptions}
                  value={def.columns}
                  onChange={(v) => update({ columns: v })}
                  searchable
                  maxValues={30}
                  error={def.columns.length === 0 ? 'Pick at least one column' : undefined}
                />
                <Group gap="sm" align="flex-end" wrap="nowrap">
                  <Select
                    label="Sort by"
                    placeholder="Employee code"
                    data={colOptions}
                    value={def.sort?.column ?? null}
                    clearable
                    style={{ flex: 1 }}
                    onChange={(v) => update({ sort: v ? { column: v, dir: def.sort?.dir ?? 'asc' } : null })}
                  />
                  <Select
                    aria-label="Sort direction"
                    data={[
                      { value: 'asc', label: 'A to Z' },
                      { value: 'desc', label: 'Z to A' },
                    ]}
                    value={def.sort?.dir ?? 'asc'}
                    w={110}
                    disabled={!def.sort}
                    allowDeselect={false}
                    onChange={(v) => def.sort && update({ sort: { column: def.sort.column, dir: v ?? 'asc' } })}
                  />
                </Group>
                {/* RigoHR's Employee Count: counts by one or two columns, split into columns by a third. */}
                <Stack gap={6}>
                  <Select
                    label={`Count ${noun} by`}
                    placeholder="Nothing: list every row"
                    data={colOptions}
                    value={def.summary?.rows?.[0] ?? null}
                    clearable
                    searchable
                    onChange={(v) => summarise({ rows: [v, def.summary?.rows?.[1] ?? null] })}
                  />
                  {def.summary ? (
                    <>
                      <Select
                        label="Then by"
                        placeholder="Nothing"
                        data={colOptions}
                        value={def.summary.rows[1] ?? null}
                        clearable
                        searchable
                        onChange={(v) => summarise({ rows: [def.summary.rows[0], v] })}
                      />
                      <Select
                        label="Split columns by"
                        placeholder="Nothing"
                        description="At most 20 values, such as gender or job status."
                        data={colOptions}
                        value={def.summary.pivot ?? null}
                        clearable
                        searchable
                        onChange={(v) => summarise({ pivot: v })}
                      />
                      <Group gap="xs" grow align="flex-start">
                        <Select
                          label="Show"
                          data={MEASURES}
                          value={def.summary.measure ?? 'count'}
                          allowDeselect={false}
                          onChange={(v) => summarise({ measure: v ?? 'count' })}
                        />
                        {def.summary.measure && def.summary.measure !== 'count' ? (
                          <Select
                            label="Of"
                            placeholder="A number column"
                            data={numberOptions}
                            value={def.summary.of ?? null}
                            searchable
                            onChange={(v) => summarise({ of: v })}
                          />
                        ) : null}
                      </Group>
                    </>
                  ) : null}
                </Stack>
                <Stack gap={4}>
                  <Text size="sm" fw={500} id="report-scope">
                    Scope
                  </Text>
                  <SegmentedControl
                    fullWidth
                    aria-labelledby="report-scope"
                    data={SCOPES}
                    value={scopeOf(def)}
                    onChange={(v) => update({ scope: v, includeExited: undefined })}
                  />
                </Stack>
                <DateField
                  label="Report date"
                  description="Who is active or has left, and their placement, age and years of service, on this day."
                  value={def.asOf || todayNpt()}
                  onChange={(v) => update({ asOf: v && v !== todayNpt() ? v : null })}
                />
                {ds.window ? (
                  <>
                    <Group gap="xs" grow align="flex-start">
                      <DateField
                        label="From"
                        value={windowOf(def, todayNpt()).from}
                        onChange={(v) => update({ window: { ...windowOf(def, todayNpt()), from: v || null } })}
                      />
                      <DateField
                        label="To"
                        value={windowOf(def, todayNpt()).to}
                        onChange={(v) => update({ window: { ...windowOf(def, todayNpt()), to: v || null } })}
                      />
                    </Group>
                    <Stack gap={4}>
                      <Text size="sm" fw={500} id="report-by">
                        View by
                      </Text>
                      <SegmentedControl
                        fullWidth
                        aria-labelledby="report-by"
                        data={VIEW_BY}
                        value={def.by ?? 'branch'}
                        onChange={(v) => update({ by: v })}
                      />
                    </Stack>
                  </>
                ) : null}
              </Stack>
            </Paper>
            <Paper withBorder p="md">
              <Stack gap="sm">
                <Group justify="space-between">
                  <Group gap={6}>
                    <IconFilter size={16} stroke={1.6} />
                    <Text fw={500} size="sm">
                      Filters
                    </Text>
                  </Group>
                  <Button
                    size="compact-sm"
                    variant="subtle"
                    leftSection={<IconPlus size={14} />}
                    disabled={def.filters.length >= 15}
                    onClick={() => update({ filters: [...def.filters, { column: ds.columns[0].key, op: 'eq', value: '' }] })}
                  >
                    Add
                  </Button>
                </Group>
                {def.filters.length === 0 ? (
                  <Text size="sm" c="dimmed">
                    No filters: {everyoneText(def)} is included.
                  </Text>
                ) : null}
                {def.filters.map((f, i) => {
                  const meta = colMeta(f.column);
                  const t = meta?.type ?? 'text';
                  const ops = opsFor(meta);
                  const control = valueControl(meta, f.op);
                  const pick = picks[pickKey(f.column)] ?? [];
                  return (
                    <Paper key={i} withBorder p="xs" radius="md">
                      <Stack gap={6}>
                        <Group gap={6} wrap="nowrap">
                          <Select
                            size="xs"
                            data={colOptions}
                            value={f.column}
                            searchable
                            allowDeselect={false}
                            style={{ flex: 1 }}
                            aria-label="Column"
                            onChange={(v) => {
                              const nm = colMeta(v ?? f.column);
                              setFilter(i, { column: v ?? f.column, op: opsFor(nm)[0] ?? 'eq', value: nm?.type === 'bool' ? true : '' });
                            }}
                          />
                          <ActionIcon variant="subtle" color="gray" onClick={() => setFilter(i, null)} aria-label="Remove filter">
                            <IconX size={14} />
                          </ActionIcon>
                        </Group>
                        <Group gap={6} wrap="nowrap">
                          <Select
                            size="xs"
                            w={140}
                            data={ops.map((o) => ({ value: o, label: (t === 'date' ? DATE_OP_LABEL[o] : undefined) ?? OP_LABEL[o] }))}
                            value={f.op}
                            allowDeselect={false}
                            aria-label="Condition"
                            onChange={(v) => setFilter(i, { ...f, op: v ?? 'eq', value: valueForOp(v ?? 'eq', f.value) })}
                          />
                          {control === 'single' ? (
                            <Select
                              size="xs"
                              style={{ flex: 1 }}
                              data={pick}
                              value={typeof f.value === 'string' && f.value ? f.value : null}
                              searchable
                              aria-label="Value"
                              placeholder="Choose"
                              nothingFoundMessage="No such value"
                              onChange={(v) => setFilter(i, { ...f, value: v ?? '' })}
                            />
                          ) : control === 'multi' ? (
                            <MultiSelect
                              size="xs"
                              style={{ flex: 1 }}
                              data={pick}
                              value={Array.isArray(f.value) ? f.value : []}
                              searchable
                              maxValues={200}
                              aria-label="Values"
                              placeholder={Array.isArray(f.value) && f.value.length ? undefined : 'Choose one or more'}
                              nothingFoundMessage="No such value"
                              onChange={(v) => setFilter(i, { ...f, value: v })}
                            />
                          ) : control !== 'none' ? (
                            t === 'date' ? (
                              <DateField
                                value={typeof f.value === 'string' && f.value ? f.value : null}
                                onChange={(v) => setFilter(i, { ...f, value: v ?? '' })}
                                w={160}
                              />
                            ) : t === 'bool' ? (
                              <Select
                                size="xs"
                                style={{ flex: 1 }}
                                data={[
                                  { value: 'true', label: 'Yes' },
                                  { value: 'false', label: 'No' },
                                ]}
                                value={f.value === false ? 'false' : 'true'}
                                allowDeselect={false}
                                aria-label="Value"
                                onChange={(v) => setFilter(i, { ...f, value: v === 'true' })}
                              />
                            ) : (
                              <TextInput
                                size="xs"
                                style={{ flex: 1 }}
                                value={String(f.value ?? '')}
                                aria-label="Value"
                                inputMode={t === 'number' ? 'decimal' : 'text'}
                                onChange={(e) => setFilter(i, { ...f, value: e.currentTarget.value })}
                                onKeyDown={(e) => {
                                  if (e.key === 'Enter') void run();
                                }}
                              />
                            )
                          ) : null}
                        </Group>
                      </Stack>
                    </Paper>
                  );
                })}
              </Stack>
            </Paper>
            {STARTERS.some((s) => starterDefinition(s, datasets)) ? (
              <Paper withBorder p="md">
                <Stack gap="xs">
                  <Text fw={500} size="sm">
                    Starting reports
                  </Text>
                  {STARTERS.map((s) => {
                    const d = starterDefinition(s, datasets);
                    return d ? (
                      <Button
                        key={s.key}
                        variant="subtle"
                        color="gray"
                        size="compact-sm"
                        styles={{ inner: { justifyContent: 'flex-start' } }}
                        onClick={() => {
                          setCurrent(null);
                          setDef(d);
                          void run(d);
                        }}
                      >
                        {s.label}
                      </Button>
                    ) : null;
                  })}
                </Stack>
              </Paper>
            ) : null}
            <Paper withBorder p="md">
              <Stack gap="xs">
                <Text fw={500} size="sm">
                  Saved reports
                </Text>
                {saved.length === 0 ? (
                  <Text size="sm" c="dimmed">
                    Reports you save, and reports colleagues share, appear here.
                  </Text>
                ) : null}
                {saved.map((s) => (
                  <Group key={s.id} justify="space-between" wrap="nowrap" gap="xs">
                    <Button
                      variant={current?.id === s.id ? 'light' : 'subtle'}
                      color="gray"
                      size="compact-sm"
                      onClick={() => open(s)}
                      style={{ flex: 1, justifyContent: 'flex-start' }}
                      styles={{ inner: { justifyContent: 'flex-start' } }}
                    >
                      <Text size="sm" truncate>
                        {s.name}
                      </Text>
                    </Button>
                    {s.shared ? (
                      <Badge size="xs" variant="light" leftSection={<IconShare size={10} />}>
                        {s.mine ? 'Shared' : (s.owner_name ?? 'Shared')}
                      </Badge>
                    ) : null}
                    {s.mine ? (
                      <Menu position="bottom-end" withinPortal>
                        <Menu.Target>
                          <ActionIcon variant="subtle" color="gray" size="sm" aria-label="More">
                            <IconDots size={14} />
                          </ActionIcon>
                        </Menu.Target>
                        <Menu.Dropdown>
                          <Menu.Item
                            color="red"
                            leftSection={<IconTrash size={14} />}
                            onClick={async () => {
                              try {
                                await catalog.remove(s.id);
                                if (current?.id === s.id) setCurrent(null);
                                await loadSaved();
                                toast.ok('Report deleted');
                              } catch (e) {
                                toast.err(e);
                              }
                            }}
                          >
                            Delete
                          </Menu.Item>
                        </Menu.Dropdown>
                      </Menu>
                    ) : null}
                  </Group>
                ))}
              </Stack>
            </Paper>
          </Stack>
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 8 }}>
          {result ? (
            <Stack gap="xs">
              <Group gap="xs">
                <Text size="sm" fw={500}>
                  {scopeHeader(result.def, todayNpt())}
                </Text>
                <Badge variant="light" color="gray">
                  {result.summary
                    ? `${result.counted} ${result.def.dataset === 'employees' ? (result.counted === 1 ? 'person' : 'people') : result.counted === 1 ? 'row' : 'rows'}`
                    : `${result.total} ${result.total === 1 ? 'row' : 'rows'}`}
                </Badge>
                {result.limited ? (
                  <Text size="xs" c="dimmed">
                    Showing the first {result.rows.length}. Export CSV for all of them.
                  </Text>
                ) : null}
              </Group>
              {result.summary ? (
                <SummaryResult
                  result={result}
                  noun={result.def.dataset === 'employees' ? 'people' : 'rows'}
                  onDownload={() => catalog.runCsv(result.def, csvName()).catch((e) => toast.err(e, 'Export failed'))}
                />
              ) : (
                <ReportTable
                  columns={result.columns}
                  rows={result.rows}
                  loading={running}
                  emptyTitle="No employee records match these filters."
                  maxHeight={640}
                />
              )}
            </Stack>
          ) : (
            <EmptyState
              title="Pick your columns and filters, then run"
              hint="The preview shows up to 100 rows. Export CSV downloads every row for Excel."
              action={{ label: 'Run', onClick: () => void run() }}
            />
          )}
        </Grid.Col>
      </Grid>
      <SaveModal
        opened={saveOpen}
        onClose={() => setSaveOpen(false)}
        current={current?.mine ? current : null}
        suggestedName={current ? undefined : starter?.title}
        def={def}
        onSaved={(s) => {
          setCurrent(s);
          void loadSaved();
        }}
      />
    </Stack>
  );
}

function SaveModal({ opened, onClose, current, suggestedName, def, onSaved }) {
  const [name, setName] = useState('');
  const [desc, setDesc] = useState('');
  const [shared, setShared] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (opened) {
      setName(current?.name ?? suggestedName ?? '');
      setDesc(current?.description ?? '');
      setShared(current?.shared ?? false);
    }
  }, [opened]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = async (asNew) => {
    setBusy(true);
    try {
      const body = { name: name.trim(), description: desc.trim() || null, shared, definition: def };
      const r = current && !asNew ? await catalog.update(current.id, body) : await catalog.save(body);
      onSaved(r.report);
      onClose();
      toast.ok(`"${r.report.name}" saved`);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title={<Text fw={600}>{current ? 'Save report' : 'Save as a new report'}</Text>}>
      <Stack gap="sm">
        <TextInput label="Name" value={name} onChange={(e) => setName(e.currentTarget.value)} maxLength={120} data-autofocus required />
        <Textarea label="Description" value={desc} onChange={(e) => setDesc(e.currentTarget.value)} maxLength={500} autosize minRows={2} />
        <Switch label="Share with the other HR users" checked={shared} onChange={(e) => setShared(e.currentTarget.checked)} />
        <Group justify="flex-end" gap="xs">
          {current ? (
            <Button variant="default" onClick={() => void save(true)} loading={busy} disabled={!name.trim()}>
              Save as new
            </Button>
          ) : null}
          <Button onClick={() => void save(false)} loading={busy} disabled={!name.trim()}>
            Save
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
