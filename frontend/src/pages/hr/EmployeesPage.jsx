import {
  Alert,
  Button,
  Code,
  Group,
  Input,
  List,
  Modal,
  Pill,
  SegmentedControl,
  Select,
  Stack,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { useDebouncedValue, useLocalStorage } from '@mantine/hooks';
import { IconCheck, IconFilterOff, IconPlus, IconSearch, IconUpload } from '@tabler/icons-react';
import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { employees as empApi } from '../../api';
import { people } from '../../api/people';
import { DataTable } from '../../components/DataTable';
import { EmployeeForm } from '../../components/EmployeeForm';
import { NepaliName } from '../../components/NepaliName';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { fmtAd, plural } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { dateRangeText } from '../people/drilldown';
import { PersonAvatar } from '../../components/people/PersonAvatar';

/*
 * Filters live in the URL (audit 03 §4), so a number elsewhere (Insights, the group overview) opens this list showing
 * exactly the people behind it. Names and values: search, status (active | exited | all), branchId, orgUnitId,
 * orgUnitOnly (true: not the units below), joinedFrom/joinedTo, exitedFrom/exitedTo and activeOn (YYYY-MM-DD).
 */
const DEFAULTS = {
  search: '',
  status: 'active',
  branchId: '',
  orgUnitId: '',
  orgUnitOnly: false,
  joinedFrom: '',
  joinedTo: '',
  exitedFrom: '',
  exitedTo: '',
  activeOn: '',
  // One page at a time, sorted on the server (UX-008, PERF-004). The column keys are the table's.
  sort: 'code',
  order: 'asc',
  page: 1,
};
const STATUSES = ['active', 'exited', 'all'];
const SORTS = { name: 'name', code: 'code', join: 'joined', left: 'left', status: 'status' };
const PAGE_SIZES = [25, 50, 100];
const ISO = /^\d{4}-\d{2}-\d{2}$/;
const DATE_KEYS = ['joinedFrom', 'joinedTo', 'exitedFrom', 'exitedTo', 'activeOn'];

/** The list request for these filters: only well-formed values are sent, and status "all" sends no status. */
function listParams(f, search, pageSize) {
  const p = {
    page: Math.max(1, Math.floor(f.page) || 1),
    pageSize,
    sort: SORTS[f.sort] ?? 'code',
    order: f.order === 'desc' ? 'desc' : 'asc',
  };
  if (search) p.search = search;
  if (f.status !== 'all') p.status = f.status;
  if (f.branchId) p.branchId = f.branchId;
  if (f.orgUnitId) {
    p.orgUnitId = f.orgUnitId;
    if (f.orgUnitOnly) p.orgUnitOnly = 'true';
  }
  for (const k of DATE_KEYS) if (ISO.test(f[k])) p[k] = f[k];
  return p;
}

export default function EmployeesPage() {
  const nav = useNavigate();
  const [raw, setUrl] = useUrlFilters(DEFAULTS);
  const f = STATUSES.includes(raw.status) ? raw : { ...raw, status: 'active' };
  // A new filter starts again at the first page.
  const setF = (patch) => setUrl({ page: 1, ...patch });
  const [pageSize, setPageSize] = useLocalStorage({ key: 'hj-employees-page-size', defaultValue: 50 });
  const size = PAGE_SIZES.includes(Number(pageSize)) ? Number(pageSize) : 50;
  const [search] = useDebouncedValue(f.search.trim(), 250);
  const params = listParams(f, search, size);
  const key = JSON.stringify(params);
  const q = useQuery(() => empApi.list(params), [key]);
  const structure = useQuery(() => people.structure(), []);
  const units = useMemo(() => structure.data?.units ?? [], [structure.data]);
  const branches = structure.data?.branches ?? [];
  const [create, setCreate] = useState(false);
  const [busy, setBusy] = useState(false);
  const [imp, setImp] = useState(false);
  const [csv, setCsv] = useState('');
  const [impResult, setImpResult] = useState(null);
  const [impBusy, setImpBusy] = useState(false);
  const runImport = async (dryRun) => {
    setImpBusy(true);
    try {
      const r = await empApi.importCsv(csv, dryRun);
      setImpResult(r);
      if (!dryRun) {
        toast.ok(`${r.imported} employees imported.`);
        await q.reload();
      }
    } catch (e) {
      const err = e;
      if (Array.isArray(err.details?.errors))
        setImpResult({ imported: 0, ...(err.details.valid !== undefined ? { valid: err.details.valid } : {}), errors: err.details.errors });
      else setImpResult({ imported: 0, errors: [{ row: 0, message: err.message }] });
    } finally {
      setImpBusy(false);
    }
  };
  const closeImport = () => {
    setImp(false);
    setImpResult(null);
  };

  const unitName = (id) => units.find((u) => u.id === id)?.name_en;
  const branchName = (id) => branches.find((b) => b.id === id)?.name_en;
  const hasChildren = (id) => units.some((u) => u.parent_id === id);
  // Removable chips for the drill-down filters, in words (never ids).
  const chips = [];
  if (f.branchId) chips.push({ key: 'branch', label: `Branch: ${branchName(f.branchId) ?? 'a branch'}`, clear: { branchId: '' } });
  if (f.orgUnitId) {
    const name = unitName(f.orgUnitId) ?? 'a department';
    const scope = f.orgUnitOnly ? ' only' : hasChildren(f.orgUnitId) ? ' and the teams below it' : '';
    chips.push({ key: 'unit', label: `Department: ${name}${scope}`, clear: { orgUnitId: '', orgUnitOnly: false } });
  }
  if (ISO.test(f.activeOn)) chips.push({ key: 'on', label: `On the books on ${fmtAd(f.activeOn)}`, clear: { activeOn: '' } });
  if (ISO.test(f.joinedFrom) || ISO.test(f.joinedTo))
    chips.push({
      key: 'joined',
      label: `Joined ${dateRangeText(ISO.test(f.joinedFrom) ? f.joinedFrom : '', ISO.test(f.joinedTo) ? f.joinedTo : '')}`,
      clear: { joinedFrom: '', joinedTo: '' },
    });
  if (ISO.test(f.exitedFrom) || ISO.test(f.exitedTo))
    chips.push({
      key: 'left',
      label: `Left ${dateRangeText(ISO.test(f.exitedFrom) ? f.exitedFrom : '', ISO.test(f.exitedTo) ? f.exitedTo : '')}`,
      clear: { exitedFrom: '', exitedTo: '' },
    });
  const filtered = chips.length > 0 || f.search.trim() !== '' || f.status !== 'active';
  const onlyExited = f.status === 'exited' && !chips.length && !f.search.trim();
  const clearAll = () => setF(DEFAULTS);
  const showLeft = f.status !== 'active' || chips.some((c) => c.key === 'left');

  const rows = q.data?.employees ?? [];
  const total = q.data?.total ?? rows.length;
  const errCount = impResult?.errors.length ?? 0;
  return (
    <Stack gap="md">
      <PageHeader
        title="Employees"
        subtitle="Everyone on the payroll, with their code, role and status."
        actions={
          <>
            <Button variant="default" leftSection={<IconUpload size={16} stroke={1.6} />} onClick={() => setImp(true)}>
              Import CSV
            </Button>
            <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setCreate(true)}>
              Add employee
            </Button>
          </>
        }
      />
      {/* Filters carry visible labels (UX-005: a placeholder disappears once a value is chosen). */}
      <Group gap="sm" wrap="wrap" align="flex-end">
        <TextInput
          label="Search"
          placeholder="Name or code"
          leftSection={<IconSearch size={16} stroke={1.6} />}
          value={f.search}
          onChange={(e) => setF({ search: e.currentTarget.value })}
          w={{ base: '100%', sm: 260 }}
          data-list-search
          aria-keyshortcuts="/"
        />
        <Input.Wrapper label="Status" labelElement="div" id="employees-status">
          <SegmentedControl
            value={f.status}
            onChange={(v) => setF({ status: v })}
            aria-labelledby="employees-status-label"
            display="flex"
            data={[
              { value: 'active', label: 'Active' },
              { value: 'exited', label: 'Exited' },
              { value: 'all', label: 'Everyone' },
            ]}
          />
        </Input.Wrapper>
        <Select
          label="Branch"
          placeholder="All branches"
          clearable
          value={f.branchId || null}
          onChange={(v) => setF({ branchId: v ?? '' })}
          w={{ base: 'calc(50% - 6px)', xs: 180 }}
          data={branches.map((b) => ({ value: b.id, label: b.name_en }))}
        />
        <Select
          label="Department"
          placeholder="All departments"
          clearable
          searchable
          value={f.orgUnitId || null}
          onChange={(v) => setF({ orgUnitId: v ?? '', orgUnitOnly: false })}
          w={{ base: 'calc(50% - 6px)', xs: 220 }}
          data={units.map((u) => ({ value: u.id, label: u.name_en }))}
        />
        {q.data ? (
          <Text size="sm" c="dimmed" ml="auto" className="num" aria-live="polite">
            {plural(total, 'person', 'people')}
          </Text>
        ) : null}
      </Group>
      {chips.length || filtered ? (
        <Group gap="xs" wrap="wrap" aria-label="Filters in use">
          {chips.map((c) => (
            <Pill
              key={c.key}
              size="md"
              withRemoveButton
              onRemove={() => setF(c.clear)}
              removeButtonProps={{ 'aria-label': `Remove filter: ${c.label}` }}
            >
              {c.label}
            </Pill>
          ))}
          {filtered ? (
            <Button variant="subtle" size="compact-sm" leftSection={<IconFilterOff size={14} stroke={1.6} />} onClick={clearAll}>
              Clear filters
            </Button>
          ) : null}
        </Group>
      ) : null}
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        caption="Employees"
        sort={{ key: SORTS[f.sort] ? f.sort : 'code', dir: f.order === 'desc' ? 'desc' : 'asc' }}
        onSortChange={({ key, dir }) => setF({ sort: key, order: dir })}
        pagination={{
          page: q.data?.page ?? f.page,
          pageSize: size,
          total,
          onChange: ({ page, pageSize: n }) => {
            if (n !== size) {
              setPageSize(n);
              setUrl({ page: 1 });
            } else setUrl({ page });
          },
        }}
        pageSizes={PAGE_SIZES}
        columnsId="employees"
        exportCsv={{ filename: 'employees', onExport: () => empApi.exportCsv(params) }}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        emptyTitle={onlyExited ? 'No exited employees' : filtered ? 'Nobody matches these filters' : 'No employees yet'}
        emptyHint={
          onlyExited
            ? 'People appear here once an exit date is set on their profile.'
            : filtered
              ? 'Try a different name or code, or clear the filters to see everyone who is active.'
              : 'Add your first employee, or import a CSV with emp_code and name_en columns.'
        }
        {...(filtered ? { emptyAction: { label: 'Clear filters', onClick: clearAll } } : {})}
        rowHref={(r) => `/employees/${r.id}`}
        rowLabel={(r) => `Open ${r.name_en}`}
        columns={[
          {
            key: 'name',
            header: 'Name',
            sortable: true,
            render: (r) => (
              <Group gap="sm" wrap="nowrap">
                <PersonAvatar name={r.name_en} size={32} />
                <div style={{ minWidth: 0 }}>
                  <Text size="sm" fw={500} style={{ overflowWrap: 'anywhere' }}>
                    {r.name_en}
                    {r.name_ne ? (
                      <>
                        {' '}
                        <NepaliName fw={400}>{r.name_ne}</NepaliName>
                      </>
                    ) : null}
                    {r.engagement_type === 'contract_labour' ? (
                      <>
                        {' '}
                        <Pill size="xs" title="Supplied by a labour supplier; not paid through payroll unless the supplier is set so">
                          Contract
                        </Pill>
                      </>
                    ) : null}
                  </Text>
                  {r.designation || r.email ? (
                    <Text size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
                      {r.designation ?? r.email}
                    </Text>
                  ) : null}
                </div>
              </Group>
            ),
          },
          {
            key: 'code',
            header: 'Code',
            sortable: true,
            render: (r) => (
              <Text size="sm" c="dimmed" className="num">
                {r.emp_code}
              </Text>
            ),
          },
          { key: 'join', header: 'Joined', sortable: true, render: (r) => <span className="num">{fmtAd(r.join_date)}</span> },
          ...(showLeft
            ? [
                {
                  key: 'left',
                  header: 'Left',
                  sortable: true,
                  render: (r) => <span className="num">{r.exit_date ? fmtAd(r.exit_date) : '—'}</span>,
                },
              ]
            : []),
          { key: 'status', header: 'Status', sortable: true, render: (r) => <StatusBadge status={r.status} /> },
        ]}
      />
      <Modal
        opened={create}
        onClose={() => setCreate(false)}
        title="Add employee"
        centered
        size="min(1040px, 94vw)"
        classNames={{ header: 'hj-modal-head-centred' }}
      >
        <EmployeeForm
          busy={busy}
          submitLabel="Add employee"
          centerSubmit
          onSubmit={async (draft) => {
            setBusy(true);
            try {
              const r = await empApi.create(draft);
              toast.ok('Employee added.');
              setCreate(false);
              nav(`/employees/${r.id}`);
            } finally {
              // An error goes back to the form, which shows it at the field it names (UX-005).
              setBusy(false);
            }
          }}
        />
      </Modal>
      <Modal opened={imp} onClose={closeImport} title="Import employees from CSV" size="lg" centered>
        <Stack gap="sm">
          <Text size="sm">
            Paste a CSV with a header row. Required columns: <Code>emp_code</Code> and <Code>name_en</Code>.
          </Text>
          <Text size="xs" c="dimmed">
            Optional columns: gender, dob, marital_status, join_date, designation, grade, phone, email, regime, ssf_id, pan, bank_code,
            bank_branch, bank_account, ot_eligible. Dates use YYYY-MM-DD.
          </Text>
          <Textarea
            value={csv}
            onChange={(e) => {
              setCsv(e.currentTarget.value);
              setImpResult(null);
            }}
            autosize
            minRows={6}
            maxRows={14}
            placeholder={'emp_code,name_en,join_date,designation,work_from_home\nE010,Hari Lal,2026-01-01,Accountant,yes'}
            ff="monospace"
            fz="xs"
            aria-label="CSV contents"
          />
          {impResult ? (
            errCount ? (
              <Alert
                color="red"
                variant="light"
                title={`${errCount} ${errCount === 1 ? 'row needs' : 'rows need'} fixing before you can import`}
              >
                <List size="xs" spacing={2}>
                  {impResult.errors.slice(0, 20).map((e, i) => (
                    <List.Item key={i}>
                      {e.row ? `Row ${e.row}: ` : ''}
                      {e.message}
                    </List.Item>
                  ))}
                </List>
                {errCount > 20 ? (
                  <Text size="xs" c="dimmed" mt={4}>
                    and {errCount - 20} more
                  </Text>
                ) : null}
              </Alert>
            ) : (
              <Alert
                color="green"
                variant="light"
                icon={<IconCheck size={16} stroke={1.6} />}
                title={`${impResult.valid ?? impResult.imported} ${(impResult.valid ?? impResult.imported) === 1 ? 'row' : 'rows'} valid`}
              />
            )
          ) : null}
          <Group justify="space-between" wrap="wrap">
            <Text size="xs" c="dimmed">
              Check the file first. Nothing is saved until you import.
            </Text>
            <Group gap="xs">
              <Button variant="default" loading={impBusy} disabled={!csv.trim()} onClick={() => runImport(true)}>
                Check file
              </Button>
              <Button
                leftSection={<IconUpload size={16} stroke={1.6} />}
                loading={impBusy}
                disabled={!csv.trim() || errCount > 0 || !impResult}
                onClick={() => runImport(false)}
              >
                Import
              </Button>
            </Group>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
