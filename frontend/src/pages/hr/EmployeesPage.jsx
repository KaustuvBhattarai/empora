import { Button, Group, Input, Modal, Pill, SegmentedControl, Select, Stack, Text, TextInput } from '@mantine/core';
import { useDebouncedValue, useLocalStorage } from '@mantine/hooks';
import { IconFilterOff, IconPlus, IconSearch, IconUpload } from '@tabler/icons-react';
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
  return (
    <Stack gap="md">
      <PageHeader
        title="Employees"
        subtitle="Everyone on the payroll, with their code, role and status."
        actions={
          <>
            <Button variant="default" leftSection={<IconUpload size={16} stroke={1.6} />} onClick={() => nav('/settings/data-import')}>
              Import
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
    </Stack>
  );
}
