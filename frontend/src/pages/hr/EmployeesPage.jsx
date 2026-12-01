import {
  Button,
  Checkbox,
  Group,
  Input,
  Modal,
  Pill,
  Popover,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
} from '@mantine/core';
import { useDebouncedValue, useLocalStorage } from '@mantine/hooks';
import { IconAdjustmentsHorizontal, IconFilterOff, IconPlus, IconSearch, IconUpload } from '@tabler/icons-react';
import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { employees as empApi } from '../../api';
import { jobArchitecture } from '../../api/admin';
import { people } from '../../api/people';
import { workforce } from '../../api/workforce';
import { DataTable } from '../../components/DataTable';
import { EmployeeForm } from '../../components/EmployeeForm';
import { NepaliName } from '../../components/NepaliName';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import {
  DEFAULTS,
  EXTRA_FILTERS,
  JOB_STATUS_EXTRA,
  PROVINCES,
  SORTS,
  STATUSES,
  exportColumns,
  listParams,
  moreInUse,
  statusOf,
} from '../../lib/employeeList';
import { fmtAd, plural } from '../../lib/format';
import { listOptions } from '../../lib/managedLists';
import { CIVIL_STATUS } from '../../lib/personalInfo';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { dateRangeText } from '../people/drilldown';
import { PersonAvatar } from '../../components/people/PersonAvatar';

/*
 * Filters live in the URL (audit 03 §4; lib/employeeList.js), so a number elsewhere (Insights, the group overview, a
 * dashboard) opens this list showing exactly the people behind it. Names and values: search, status (active | retired
 * | exited | all), branchId, orgUnitId, orgUnitOnly (true: not the units below), joinedFrom/joinedTo,
 * exitedFrom/exitedTo and activeOn (YYYY-MM-DD), and Rigo's filters (CH-4): jobLevel, designation, workerCategoryId,
 * businessUnit, province, workLocation, cluster, contractorId, functionalTitle, gender, civilStatus.
 */
const PAGE_SIZES = [25, 50, 100];
const ISO = /^\d{4}-\d{2}-\d{2}$/;
const GENDERS = [
  { value: 'female', label: 'Female' },
  { value: 'male', label: 'Male' },
  { value: 'other', label: 'Other' },
];
const EMPLOYMENT = { regular: 'Regular', work_based: 'Work-based', time_based: 'Time-based', casual: 'Casual', part_time: 'Part-time' };

/** Two lines in a cell: the first in the text colour, the second dimmed (Rigo's "Level and job title" and so on). */
function TwoLines({ top, bottom }) {
  if (!top && !bottom) return <Text size="sm">—</Text>;
  return (
    <div style={{ minWidth: 0 }}>
      <Text size="sm" style={{ overflowWrap: 'anywhere' }}>
        {top || '—'}
      </Text>
      {bottom ? (
        <Text size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
          {bottom}
        </Text>
      ) : null}
    </div>
  );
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
  // The choices of Rigo's filters: the managed lists, job statuses and outsourced companies.
  const levels = useQuery(() => people.listItems('levels'), []);
  const bizUnits = useQuery(() => people.listItems('business-units'), []);
  const locations = useQuery(() => people.listItems('locations'), []);
  const families = useQuery(() => jobArchitecture.families(), []);
  const categories = useQuery(() => workforce.categories(), []);
  const suppliers = useQuery(() => workforce.contractors(), []);
  const designations = [...new Set((structure.data?.designations ?? []).map((x) => x.name_en))].sort();
  const options = {
    jobLevel: listOptions(levels.data?.items, f.jobLevel),
    businessUnit: listOptions(bizUnits.data?.items, f.businessUnit),
    workLocation: listOptions(locations.data?.items, f.workLocation),
    designation: [...(f.designation && !designations.includes(f.designation) ? [f.designation] : []), ...designations],
    jobFamilyId: (families.data?.items ?? []).map((x) => ({ value: x.id, label: x.name_en })),
    levelMismatch: [{ value: 'true', label: 'Yes' }],
    workerCategoryId: [...(categories.data?.categories ?? []).map((c) => ({ value: c.id, label: c.name_en })), ...JOB_STATUS_EXTRA],
    contractorId: (suppliers.data?.contractors ?? []).map((c) => ({ value: c.id, label: c.name })),
    province: PROVINCES,
    gender: GENDERS,
    civilStatus: CIVIL_STATUS,
  };
  const optionLabel = (key, value) => {
    const o = (options[key] ?? []).find((x) => (typeof x === 'string' ? x : x.value) === value);
    return typeof o === 'string' ? o : (o?.label ?? value);
  };
  const filterSelect = (key, label, w = { base: 'calc(50% - 6px)', xs: 180 }) => (
    <Select
      key={key}
      label={label}
      placeholder="Any"
      clearable
      searchable
      value={f[key] || null}
      onChange={(v) => setF({ [key]: v ?? '' })}
      w={w}
      data={options[key]}
      nothingFoundMessage="Nothing by that name"
    />
  );
  const filterText = (key, label) => (
    <TextInput
      key={key}
      label={label}
      placeholder="Any"
      description="The whole name"
      value={f[key]}
      onChange={(e) => setF({ [key]: e.currentTarget.value })}
    />
  );
  const more = moreInUse(f);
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
  for (const x of EXTRA_FILTERS)
    if (String(f[x.key] ?? '').trim())
      chips.push({ key: x.key, label: `${x.label}: ${optionLabel(x.key, f[x.key])}`, clear: { [x.key]: '' } });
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
  const onlyExited = (f.status === 'exited' || f.status === 'retired') && !chips.length && !f.search.trim();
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
          placeholder="Name, code or EIN"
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
              { value: 'retired', label: 'Retired' },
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
        {filterSelect('jobLevel', 'Level')}
        {filterSelect('designation', 'Job title', { base: 'calc(50% - 6px)', xs: 220 })}
        {filterSelect('jobFamilyId', 'Job family')}
        {filterSelect('workerCategoryId', 'Job status')}
        <Popover position="bottom-start" shadow="md" trapFocus returnFocus withinPortal width={420}>
          <Popover.Target>
            <Button variant="default" leftSection={<IconAdjustmentsHorizontal size={16} stroke={1.6} />}>
              {more ? `More filters (${more})` : 'More filters'}
            </Button>
          </Popover.Target>
          <Popover.Dropdown role="dialog" aria-label="More filters">
            <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="sm" verticalSpacing="sm">
              {filterSelect('businessUnit', 'Unit', '100%')}
              {filterSelect('province', 'Region', '100%')}
              {filterSelect('workLocation', 'Location', '100%')}
              {filterSelect('contractorId', 'Outsourced company', '100%')}
              {filterSelect('gender', 'Gender', '100%')}
              {filterSelect('civilStatus', 'Marital status', '100%')}
              {filterText('cluster', 'Cluster')}
              {filterText('functionalTitle', 'Functional title')}
              <Checkbox
                label="Level doesn't match title"
                description="The level is not one of the job title's levels"
                checked={f.levelMismatch === 'true'}
                onChange={(e) => setF({ levelMismatch: e.currentTarget.checked ? 'true' : '' })}
              />
            </SimpleGrid>
          </Popover.Dropdown>
        </Popover>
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
        // The download is the same filtered list, with the columns shown (CH-4).
        exportCsv={{ filename: 'employees', onExport: (shown) => empApi.exportCsv({ ...params, columns: exportColumns(shown) }) }}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        emptyTitle={
          onlyExited
            ? f.status === 'retired'
              ? 'No retired employees'
              : 'No exited employees'
            : filtered
              ? 'Nobody matches these filters'
              : 'No employees yet'
        }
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
            header: 'Employee name',
            sortable: true,
            render: (r) => (
              <Group gap="sm" wrap="nowrap">
                <PersonAvatar id={r.id} hasAvatar={r.has_avatar} name={r.name_en} size={32} />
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
                  <Text size="xs" c="dimmed" className="num" style={{ overflowWrap: 'anywhere' }}>
                    {[r.emp_code, r.alt_code].filter(Boolean).join(' · ')}
                  </Text>
                </div>
              </Group>
            ),
          },
          {
            key: 'code',
            header: 'Code',
            sortable: true,
            defaultHidden: true,
            render: (r) => (
              <Text size="sm" c="dimmed" className="num">
                {r.emp_code}
              </Text>
            ),
          },
          { key: 'level', header: 'Level and job title', render: (r) => <TwoLines top={r.job_level} bottom={r.designation} /> },
          { key: 'place', header: 'Branch and department', render: (r) => <TwoLines top={r.branch_name} bottom={r.org_unit_name} /> },
          { key: 'category', header: 'Job status', render: (r) => <Text size="sm">{r.worker_category_name ?? '—'}</Text> },
          {
            key: 'unitLocation',
            header: 'Unit and location',
            defaultHidden: true,
            render: (r) => <TwoLines top={r.business_unit} bottom={r.work_location} />,
          },
          {
            key: 'regionCluster',
            header: 'Region and cluster',
            defaultHidden: true,
            render: (r) => <TwoLines top={r.province} bottom={r.cluster} />,
          },
          {
            key: 'functionalTitle',
            header: 'Functional title',
            defaultHidden: true,
            render: (r) => <Text size="sm">{r.functional_title || '—'}</Text>,
          },
          {
            key: 'employmentType',
            header: 'Employee type',
            defaultHidden: true,
            render: (r) => <Text size="sm">{EMPLOYMENT[r.employment_type] ?? r.employment_type ?? '—'}</Text>,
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
          { key: 'status', header: 'Status', sortable: true, render: (r) => <StatusBadge status={statusOf(r)} /> },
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
