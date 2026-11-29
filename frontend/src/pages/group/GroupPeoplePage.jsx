import { Button, Group, Pagination, Paper, Pill, Select, SimpleGrid, Stack, Text, TextInput } from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { IconDownload, IconSearch } from '@tabler/icons-react';
import { useState } from 'react';
import { group as groupApi } from '../../api/group';
import { useCompanies } from '../../auth/CompaniesProvider';
import { HBars } from '../../components/charts/Charts';
import { DataTable } from '../../components/DataTable';
import { ErrorState } from '../../components/feedback';
import { SwitchLink } from '../../components/group/SwitchLink';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { fmtDate, plural } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters, withFilters } from '../../lib/useUrlFilters';

const PAGE_SIZE = 50;
const STATUS = [
  { value: 'active', label: 'Active' },
  { value: 'exited', label: 'Exited' },
  { value: 'all', label: 'Everyone' },
];
const GENDER = [
  { value: 'male', label: 'Male' },
  { value: 'female', label: 'Female' },
  { value: 'other', label: 'Other' },
];
const EMPLOYMENT = [
  { value: 'regular', label: 'Regular' },
  { value: 'work_based', label: 'Work based' },
  { value: 'time_based', label: 'Time based' },
  { value: 'casual', label: 'Casual' },
  { value: 'part_time', label: 'Part time' },
];
const SORT = [
  { value: 'name', label: 'Name' },
  { value: 'company', label: 'Company' },
  { value: 'code', label: 'Code' },
  { value: '-joined', label: 'Newest joiners' },
  { value: 'joined', label: 'Longest serving' },
];

/*
 * Filters live in the URL (audit 03 §4): companyId, status (active | exited | all), gender, employmentType, branch,
 * department (exact names), q, sort and activeOn (YYYY-MM-DD: employed that day, the group overview's headcount).
 */
const DEFAULTS = {
  companyId: '',
  status: 'active',
  gender: '',
  employmentType: '',
  branch: '',
  department: '',
  q: '',
  sort: 'name',
  activeOn: '',
};
const ISO = /^\d{4}-\d{2}-\d{2}$/;

export default function GroupPeoplePage() {
  const { me } = useCompanies();
  const [f, setF] = useUrlFilters(DEFAULTS);
  const [qText] = useDebouncedValue(f.q, 300);
  const [branchQ] = useDebouncedValue(f.branch, 400);
  const [deptQ] = useDebouncedValue(f.department, 400);

  const params = {
    companyId: f.companyId || null,
    status: STATUS.some((x) => x.value === f.status) ? f.status : 'active',
    gender: f.gender || null,
    employmentType: f.employmentType || null,
    branch: branchQ.trim(),
    department: deptQ.trim(),
    q: qText.trim(),
    sort: SORT.some((x) => x.value === f.sort) ? f.sort : 'name',
    activeOn: ISO.test(f.activeOn) ? f.activeOn : null,
  };
  const key = JSON.stringify(params);
  // A new filter starts again on page 1.
  const [paging, setPaging] = useState({ key, page: 1 });
  const page = paging.key === key ? paging.page : 1;
  const setPage = (n) => setPaging({ key, page: n });
  const q = useQuery(() => groupApi.people({ ...params, page, pageSize: PAGE_SIZE }), [key, page]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k) => (v) => setF({ [k]: v ?? DEFAULTS[k] });
  const isHrIn = (companyId) => {
    const c = me?.companies?.find((x) => x.id === companyId);
    return !!c && (c.roles.includes('admin') || c.roles.includes('hr'));
  };
  const d = q.data;
  const pages = d ? Math.max(1, Math.ceil(d.total / d.pageSize)) : 1;
  const csv = (fn) => fn(params).catch((e) => toast.err(e, 'Download failed'));
  // A breakdown bar narrows the list to the people it counts (the filter it stands for, on this page).
  const linkWith = (patch) =>
    withFilters('/group/people', Object.fromEntries(Object.entries({ ...f, ...patch }).filter(([k, v]) => v !== DEFAULTS[k])));
  const drill = (dim, label) => {
    const lower = String(label).toLowerCase();
    if (dim === 'company') {
      const hits = (d?.companies ?? []).filter((c) => c.name === label);
      return hits.length === 1 ? { companyId: hits[0].id } : null;
    }
    if (dim === 'branch') return label === 'No branch' ? null : { branch: label };
    if (dim === 'department') return label === 'No department' ? null : { department: label };
    if (dim === 'gender') {
      const g = GENDER.find((x) => x.label.toLowerCase() === lower);
      return g ? { gender: g.value } : null;
    }
    if (dim === 'employment_type') {
      const e = EMPLOYMENT.find((x) => x.label.toLowerCase() === lower);
      return e ? { employmentType: e.value } : null;
    }
    return null;
  };

  return (
    <Stack gap="lg">
      <PageHeader
        title="Group people"
        subtitle="Everyone in the companies of the group you can see, with headcount by company, branch, department, gender and employment type."
        actions={
          <>
            <Button
              variant="default"
              size="sm"
              leftSection={<IconDownload size={16} stroke={1.6} />}
              onClick={() => csv(groupApi.peopleCsv)}
            >
              People CSV
            </Button>
            <Button
              variant="default"
              size="sm"
              leftSection={<IconDownload size={16} stroke={1.6} />}
              onClick={() => csv(groupApi.breakdownsCsv)}
            >
              Breakdowns CSV
            </Button>
          </>
        }
      />
      <Paper withBorder p="md">
        <SimpleGrid cols={{ base: 1, xs: 2, md: 4 }} spacing="sm">
          <TextInput
            label="Search"
            placeholder="Name, code or email"
            leftSection={<IconSearch size={15} stroke={1.6} />}
            data-list-search
            aria-keyshortcuts="/"
            value={f.q}
            onChange={(e) => setF({ q: e.currentTarget.value })}
          />
          <Select
            label="Company"
            placeholder="All companies"
            clearable
            data={(d?.companies ?? []).map((c) => ({ value: c.id, label: c.name }))}
            value={f.companyId || null}
            onChange={set('companyId')}
          />
          <Select label="Status" data={STATUS} value={params.status} onChange={set('status')} allowDeselect={false} />
          <Select label="Sort by" data={SORT} value={params.sort} onChange={set('sort')} allowDeselect={false} />
          <Select label="Gender" placeholder="Any gender" clearable data={GENDER} value={f.gender || null} onChange={set('gender')} />
          <Select
            label="Employment type"
            placeholder="Any employment type"
            clearable
            data={EMPLOYMENT}
            value={f.employmentType || null}
            onChange={set('employmentType')}
          />
          <TextInput
            label="Branch"
            placeholder="Exact branch name"
            value={f.branch}
            onChange={(e) => setF({ branch: e.currentTarget.value })}
          />
          <TextInput
            label="Department"
            placeholder="Exact department name"
            value={f.department}
            onChange={(e) => setF({ department: e.currentTarget.value })}
          />
        </SimpleGrid>
      </Paper>
      {params.activeOn ? (
        <Group gap="xs">
          <Pill
            size="md"
            withRemoveButton
            onRemove={() => setF({ activeOn: '' })}
            removeButtonProps={{ 'aria-label': `Remove filter: employed on ${fmtDate(params.activeOn)}` }}
          >
            Employed on {fmtDate(params.activeOn)}
          </Pill>
        </Group>
      ) : null}

      {d ? (
        <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }} spacing="md">
          {d.breakdowns.map((b) => (
            <Paper withBorder p="lg" key={b.key}>
              <Group justify="space-between" mb="sm">
                <Text fw={600} size="sm">
                  By {b.title.toLowerCase()}
                </Text>
                <Text size="xs" c="dimmed">
                  {d.total.toLocaleString('en-US')} people
                </Text>
              </Group>
              {b.totals.length ? (
                <HBars
                  data={b.totals.map((r) => {
                    const patch = drill(b.key, r.label);
                    return patch ? { ...r, to: linkWith(patch) } : r;
                  })}
                  max={8}
                  linkLabel={(r) => `${r.label}: ${plural(r.value, 'person', 'people')}. Show them`}
                />
              ) : (
                <Text size="sm" c="dimmed">
                  No one matches.
                </Text>
              )}
            </Paper>
          ))}
        </SimpleGrid>
      ) : null}

      <div>
        <SectionTitle hint={d ? `${d.total.toLocaleString('en-US')} people match` : undefined}>Directory</SectionTitle>
        {q.error ? (
          <ErrorState error={q.error} title="Could not load the directory" onRetry={() => void q.reload()} />
        ) : (
          <DataTable
            rows={d?.items ?? []}
            rowKey={(p) => p.id}
            loading={q.loading}
            emptyTitle="No people match these filters."
            columns={[
              { key: 'empCode', header: 'Code', width: 100, render: (p) => <span className="num">{p.empCode}</span> },
              {
                key: 'name',
                header: 'Name',
                render: (p) =>
                  isHrIn(p.companyId) ? (
                    <SwitchLink companyId={p.companyId} to={`/employees/${p.id}`}>
                      {p.name}
                    </SwitchLink>
                  ) : (
                    <Text size="sm">{p.name}</Text>
                  ),
              },
              { key: 'companyName', header: 'Company' },
              { key: 'designation', header: 'Designation', render: (p) => p.designation ?? '—' },
              { key: 'department', header: 'Department', render: (p) => p.department ?? '—' },
              { key: 'branch', header: 'Branch', render: (p) => p.branch ?? '—' },
              { key: 'employmentType', header: 'Type', render: (p) => p.employmentTypeLabel || '—' },
              { key: 'joinDate', header: 'Joined', render: (p) => (p.joinDate ? fmtDate(p.joinDate) : '—') },
              { key: 'status', header: 'Status', render: (p) => <StatusBadge status={p.status} /> },
            ]}
          />
        )}
        {pages > 1 ? (
          <Group justify="center" mt="md">
            <Pagination total={pages} value={page} onChange={setPage} size="sm" />
          </Group>
        ) : null}
      </div>
    </Stack>
  );
}
