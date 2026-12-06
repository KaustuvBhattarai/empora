import { Button, Group, Select, Stack, Text, TextInput } from '@mantine/core';
import { useLocalStorage } from '@mantine/hooks';
import { IconFilterOff, IconSearch } from '@tabler/icons-react';
import { people } from '../../api/people';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { plural } from '../../lib/format';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const PAGE_SIZES = [25, 50, 100];
const STATUS = [
  { value: 'active', label: 'Active' },
  { value: 'exited', label: 'Retired' },
  { value: 'all', label: 'All' },
];
// Filters in the URL so a link can open the report already filtered.
const DEFAULTS = { q: '', branchId: '', orgUnitId: '', status: 'active', page: 1 };
const NO_FILTERS = { q: '', branchId: '', orgUnitId: '', status: 'active' };

/** The employee's name over their code, as the people list shows it. */
function Person({ row }) {
  return (
    <div>
      <Text size="sm" fw={500}>
        {row.employee}
      </Text>
      <Text size="xs" c="dimmed">
        {row.emp_code}
      </Text>
    </div>
  );
}

/**
 * A company-scoped record report (RP-18): the education, previous employment or references on file for everyone, with
 * each person's branch and department, a filter bar (search, branch, department, job status) and a CSV of the same
 * view. `kind` names the endpoint; `columns` are the record's own columns after Employee, Department and Branch.
 */
export function RecordReportPage({ kind, title, subtitle, columns, columnsId, filename, noun, emptyHint }) {
  const [raw, setUrl] = useUrlFilters(DEFAULTS);
  const setF = (patch) => setUrl({ page: 1, ...patch });
  const [pageSize, setPageSize] = useLocalStorage({ key: `hj-${kind}-report-page-size`, defaultValue: 50 });
  const size = PAGE_SIZES.includes(Number(pageSize)) ? Number(pageSize) : 50;
  const params = {
    status: raw.status || 'active',
    ...(raw.q ? { q: raw.q } : {}),
    ...(raw.branchId ? { branchId: raw.branchId } : {}),
    ...(raw.orgUnitId ? { orgUnitId: raw.orgUnitId } : {}),
    page: Number(raw.page) || 1,
    pageSize: size,
  };
  const q = useQuery(() => people.recordReport(kind, params), [JSON.stringify(params)]);
  const structure = useQuery(() => people.structure(), []);
  const rows = q.data?.items ?? [];
  const total = q.data?.total ?? 0;
  const filtered = !!(raw.q || raw.branchId || raw.orgUnitId || (raw.status && raw.status !== 'active'));
  const allColumns = [
    { key: 'employee', header: 'Employee', render: (r) => <Person row={r} /> },
    { key: 'department', header: 'Department', render: (r) => r.department ?? '—' },
    { key: 'branch', header: 'Branch', render: (r) => r.branch ?? '—', hideOnMobile: true },
    ...columns,
  ];
  return (
    <Stack gap="md">
      <PageHeader title={title} subtitle={subtitle} />
      <Group gap="sm" wrap="wrap" align="flex-end">
        <TextInput
          label="Search"
          leftSection={<IconSearch size={16} stroke={1.6} />}
          placeholder="Name or code"
          value={raw.q}
          onChange={(e) => setF({ q: e.currentTarget.value })}
          w={{ base: '100%', xs: 220 }}
        />
        <Select
          label="Branch"
          placeholder="All branches"
          clearable
          searchable
          value={raw.branchId || null}
          onChange={(v) => setF({ branchId: v ?? '' })}
          w={{ base: 'calc(50% - 6px)', xs: 190 }}
          data={(structure.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
        />
        <Select
          label="Department"
          placeholder="All departments"
          clearable
          searchable
          value={raw.orgUnitId || null}
          onChange={(v) => setF({ orgUnitId: v ?? '' })}
          w={{ base: 'calc(50% - 6px)', xs: 210 }}
          data={(structure.data?.units ?? []).map((u) => ({ value: u.id, label: u.name_en }))}
        />
        <Select
          label="Job status"
          data={STATUS}
          value={raw.status || 'active'}
          onChange={(v) => setF({ status: v ?? 'active' })}
          allowDeselect={false}
          w={{ base: 'calc(50% - 6px)', xs: 140 }}
        />
        {filtered ? (
          <Button
            variant="subtle"
            size="compact-sm"
            mb={6}
            leftSection={<IconFilterOff size={14} stroke={1.6} />}
            onClick={() => setF(NO_FILTERS)}
          >
            Clear filters
          </Button>
        ) : null}
        {q.data ? (
          <Text size="sm" c="dimmed" ml="auto" className="num" aria-live="polite">
            {plural(total, noun ?? 'record', `${noun ?? 'record'}s`)}
          </Text>
        ) : null}
      </Group>
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        caption={title}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        columnsId={columnsId}
        columns={allColumns}
        pagination={{
          page: q.data?.page ?? params.page,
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
        exportCsv={{ filename, onExport: () => people.recordReportCsv(kind, params, `${filename}.csv`) }}
        emptyTitle={filtered ? 'No records match these filters' : emptyHint ? emptyHint : 'Nothing on file yet'}
        emptyHint={filtered ? 'Try another search or clear the filters.' : undefined}
        {...(filtered ? { emptyAction: { label: 'Clear filters', onClick: () => setF(NO_FILTERS) } } : {})}
      />
    </Stack>
  );
}
