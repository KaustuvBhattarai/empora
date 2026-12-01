import {
  Anchor,
  Badge,
  Button,
  Group,
  Paper,
  Pill,
  SegmentedControl,
  Select,
  SimpleGrid,
  Skeleton,
  Stack,
  Text,
  TextInput,
  UnstyledButton,
} from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { IconSearch, IconUsers } from '@tabler/icons-react';
import { useState } from 'react';
import { people } from '../../api/people';
import { DataTable } from '../../components/DataTable';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/feedback';
import { StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { PersonAvatar } from '../../components/people/PersonAvatar';
import { PersonCardModal } from '../../components/people/PersonCardModal';
import { plural } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

function PersonTile({ p, onOpen }) {
  return (
    <UnstyledButton onClick={onOpen}>
      <Paper withBorder p="md" h="100%">
        <Group gap="md" wrap="nowrap" align="flex-start">
          <PersonAvatar id={p.id} name={p.name_en} hasAvatar={p.has_avatar} size={44} aria-hidden />
          <div style={{ minWidth: 0 }}>
            <Text fw={600} size="sm" style={{ overflowWrap: 'anywhere' }}>
              {p.name_en}
            </Text>
            <Text size="xs" c="dimmed">
              {p.designation ?? '—'}
            </Text>
            {p.functional_title ? (
              <Text size="xs" c="dimmed">
                {p.functional_title}
              </Text>
            ) : null}
            <Text size="xs" c="dimmed">
              {[p.unit_name, p.branch_name].filter(Boolean).join(' · ') || ' '}
            </Text>
            {p.temp_assignment ? (
              <Badge size="xs" variant="light" color={p.temp_assignment.kind === 'acting' ? 'violet' : 'cyan'} mt={4}>
                {p.temp_assignment.kind === 'acting' ? 'Acting' : 'Deputed to'} {p.temp_assignment.label ?? ''}
              </Badge>
            ) : null}
            {p.work_email ? (
              <Text size="xs" mt={4} style={{ overflowWrap: 'anywhere' }}>
                {p.work_email}
              </Text>
            ) : null}
          </div>
        </Group>
      </Paper>
    </UnstyledButton>
  );
}

/*
 * Filters live in the URL (audit 03 §4): search, orgUnitId, branchId and joinedWithin (days; the "Joined in the last
 * 30 days" number sets 30), so a shared link or a number opens the directory already filtered.
 */
const DEFAULTS = { search: '', orgUnitId: '', branchId: '', joinedWithin: 0, layout: 'cards' };
// People per page: the server says how many match in all, so the count is true and "Show more" loads the rest
// (audit 04 §13 E21: the list used to stop at 1,000 and count only those).
const PAGE = 120;

/** Everyone in the company, with work contact details only. */
export default function PeopleDirectoryPage() {
  const canOpen = useCanOpen();
  const [f, setF] = useUrlFilters(DEFAULTS);
  const joinedWithin = Number.isInteger(f.joinedWithin) && f.joinedWithin >= 1 && f.joinedWithin <= 366 ? f.joinedWithin : 0;
  const [debounced] = useDebouncedValue(f.search, 250);
  const [open, setOpen] = useState(null);
  const structure = useQuery(() => people.structure(), []);
  const summary = useQuery(() => people.summary(), []);
  const params = {
    ...(debounced.trim() ? { search: debounced.trim() } : {}),
    ...(f.orgUnitId ? { orgUnitId: f.orgUnitId } : {}),
    ...(f.branchId ? { branchId: f.branchId } : {}),
    ...(joinedWithin ? { joinedWithin } : {}),
  };
  const list = useQuery(() => people.directory({ ...params, limit: PAGE }), [debounced, f.orgUnitId, f.branchId, joinedWithin]);
  // Later pages belong to the first page they follow: a new search or filter starts again from its first page.
  const [extra, setExtra] = useState({ after: null, people: [] });
  const [loadingMore, setLoadingMore] = useState(false);
  const shown = list.data ? [...list.data.people, ...(extra.after === list.data ? extra.people : [])] : [];
  const total = list.data?.total ?? shown.length;
  const loadMore = async () => {
    setLoadingMore(true);
    try {
      const first = list.data;
      const r = await people.directory({ ...params, limit: PAGE, offset: shown.length });
      setExtra((x) => ({ after: first, people: [...(x.after === first ? x.people : []), ...r.people] }));
    } catch (e) {
      toast.err(e, 'Could not load more people');
    } finally {
      setLoadingMore(false);
    }
  };
  const s = summary.data;
  const filtered = !!(f.search.trim() || f.orgUnitId || f.branchId || joinedWithin);
  const clearAll = () => setF({ ...DEFAULTS, layout: f.layout });
  const structurePage = canOpen('/employees/structure');
  return (
    <Stack gap="lg">
      <PageHeader title="People" subtitle="Find a colleague, see who they report to and how to reach them at work." />
      {s ? (
        <StatStrip
          label="People in the company"
          stats={[
            {
              key: 'a',
              label: 'People',
              value: s.active,
              help: 'Everyone working here today. Shows the whole directory.',
              onClick: clearAll,
              active: !filtered,
            },
            {
              key: 'd',
              label: 'Departments and teams',
              value: structure.data?.units.length ?? 0,
              help: 'Departments and the teams under them.',
              ...(structurePage ? { to: '/employees/structure' } : {}),
            },
            {
              key: 'b',
              label: 'Branches',
              value: structure.data?.branches.length ?? 0,
              help: 'Offices and sites of the company.',
              ...(structurePage ? { to: '/employees/structure#branches' } : {}),
            },
            {
              key: 'j',
              label: 'Joined in the last 30 days',
              value: s.joinedLast30Days,
              help: 'People whose join date is within the last 30 days. Lists them.',
              onClick: () => setF(joinedWithin === 30 ? { joinedWithin: 0 } : { ...DEFAULTS, layout: f.layout, joinedWithin: 30 }),
              active: joinedWithin === 30,
            },
          ]}
        />
      ) : summary.error ? (
        <ErrorState compact error={summary.error} title="Could not load the headcount" onRetry={() => void summary.reload()} />
      ) : (
        <Skeleton h={88} />
      )}
      <Group gap="sm" wrap="wrap" align="flex-end">
        <TextInput
          label="Search"
          placeholder="Name, role, team or skill"
          leftSection={<IconSearch size={16} stroke={1.6} />}
          value={f.search}
          onChange={(e) => setF({ search: e.currentTarget.value })}
          style={{ flex: '1 1 260px' }}
          data-list-search
          aria-keyshortcuts="/"
        />
        <Select
          label="Department"
          placeholder="All departments"
          clearable
          searchable
          value={f.orgUnitId || null}
          onChange={(v) => setF({ orgUnitId: v ?? '' })}
          w={{ base: '100%', xs: 220 }}
          data={(structure.data?.units ?? []).map((u) => ({ value: u.id, label: u.name_en }))}
        />
        <Select
          label="Branch"
          placeholder="All branches"
          clearable
          value={f.branchId || null}
          onChange={(v) => setF({ branchId: v ?? '' })}
          w={{ base: '100%', xs: 180 }}
          data={(structure.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
        />
        <SegmentedControl
          aria-label="Show as"
          data={[
            { value: 'cards', label: 'Cards' },
            { value: 'table', label: 'Table' },
          ]}
          value={f.layout === 'table' ? 'table' : 'cards'}
          onChange={(v) => setF({ layout: v })}
        />
      </Group>
      {joinedWithin ? (
        <Group gap="xs">
          <Pill
            size="md"
            withRemoveButton
            onRemove={() => setF({ joinedWithin: 0 })}
            removeButtonProps={{ 'aria-label': `Remove filter: joined in the last ${joinedWithin} days` }}
          >
            Joined in the last {joinedWithin} days
          </Pill>
        </Group>
      ) : null}
      {list.loading && !list.data ? (
        <SimpleGrid cols={{ base: 1, sm: 2, lg: 3, xl: 4 }}>
          {Array.from({ length: 8 }, (_, i) => (
            <Skeleton key={i} h={92} radius="md" />
          ))}
        </SimpleGrid>
      ) : list.error ? (
        <ErrorState error={list.error} title="Could not load the directory" onRetry={() => void list.reload()} />
      ) : list.data?.disabled ? (
        <EmptyState
          icon={<IconUsers size={20} stroke={1.6} />}
          title="The team directory is switched off"
          hint="Your company does not show the directory to employees. Ask HR if you need to find someone."
        />
      ) : !shown.length ? (
        <EmptyState
          icon={<IconUsers size={20} stroke={1.6} />}
          title={filtered ? 'Nobody matches that search' : 'No one here yet'}
          hint={filtered ? 'Try a shorter name, or clear the filters.' : 'People appear here once HR adds employees.'}
          {...(filtered ? { action: { label: 'Clear filters', onClick: clearAll } } : {})}
        />
      ) : (
        <>
          <Text size="xs" c="dimmed" aria-live="polite">
            {shown.length < total
              ? `Showing ${shown.length.toLocaleString('en-US')} of ${plural(total, 'person', 'people')}`
              : plural(total, 'person', 'people')}
          </Text>
          {f.layout === 'table' ? (
            <DataTable
              rows={shown}
              rowKey={(p) => p.id}
              columns={[
                {
                  key: 'name',
                  header: 'Name',
                  render: (p) => (
                    <Group gap="sm" wrap="nowrap">
                      <PersonAvatar id={p.id} name={p.name_en} hasAvatar={p.has_avatar} size={28} aria-hidden />
                      <Anchor component="button" type="button" size="sm" fw={500} onClick={() => setOpen(p.id)}>
                        {p.name_en}
                      </Anchor>
                    </Group>
                  ),
                },
                { key: 'job', header: 'Job title', render: (p) => p.designation ?? '—' },
                ...(shown.some((p) => p.functional_title)
                  ? [{ key: 'functional', header: 'Functional title', render: (p) => p.functional_title ?? '—' }]
                  : []),
                { key: 'unit', header: 'Department', render: (p) => p.unit_name ?? '—' },
                { key: 'branch', header: 'Branch', render: (p) => p.branch_name ?? '—' },
                { key: 'manager', header: 'Manager', render: (p) => p.manager_name ?? '—' },
                { key: 'phone', header: 'Phone', render: (p) => p.work_phone ?? '—' },
                { key: 'email', header: 'E-mail', render: (p) => p.work_email ?? '—' },
              ]}
            />
          ) : (
            <SimpleGrid cols={{ base: 1, sm: 2, lg: 3, xl: 4 }} spacing="sm">
              {shown.map((p) => (
                <PersonTile key={p.id} p={p} onOpen={() => setOpen(p.id)} />
              ))}
            </SimpleGrid>
          )}
          {shown.length < total ? (
            <Group justify="center">
              <Button variant="default" loading={loadingMore} onClick={loadMore}>
                Show {Math.min(PAGE, total - shown.length).toLocaleString('en-US')} more
              </Button>
            </Group>
          ) : null}
        </>
      )}
      <PersonCardModal id={open} onClose={() => setOpen(null)} />
    </Stack>
  );
}
