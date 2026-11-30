import { Anchor, Box, Group, Paper, SegmentedControl, Skeleton, Stack, Text, TextInput } from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { IconSearch } from '@tabler/icons-react';
import { useState } from 'react';
import { people as peopleApi } from '../../api/people';
import { DataTable } from '../../components/DataTable';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { PersonAvatar } from '../../components/people/PersonAvatar';
import { PersonCardModal } from '../../components/people/PersonCardModal';
import { liveStatus, StatusBadge } from '../../components/StatusBadge';
import { RequestForMenu, RequestForWindows } from '../../components/team/RequestFor';
import { teamTree, teamViews } from '../../lib/myTeam';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

function ManagerCard({ m, onOpen }) {
  return (
    <Paper withBorder p="md" maw={520}>
      <Text size="xs" c="dimmed" mb={6}>
        Your manager
      </Text>
      <Group gap="md" wrap="nowrap" align="flex-start">
        <PersonAvatar id={m.id} name={m.name_en} hasAvatar={m.has_avatar} size={44} aria-hidden />
        <div style={{ minWidth: 0 }}>
          <Anchor component="button" type="button" fw={600} size="sm" onClick={onOpen}>
            {m.name_en}
          </Anchor>
          <Text size="xs" c="dimmed">
            {[m.designation, m.unit_name, m.branch_name].filter(Boolean).join(' · ') || ' '}
          </Text>
          <Text size="xs">{[m.work_email, m.work_phone].filter(Boolean).join(' · ')}</Text>
        </div>
      </Group>
    </Paper>
  );
}

/**
 * Rigo's My Team (CH-16): the manager card, Direct reports, My branch and My department (for a head), search, a table
 * or a tree, and "Request for…" to file leave, a time request or overtime for one person. A named proxy (CH-15) has
 * "People I file for", with only what HR let them file. Without a view in the URL the server picks the first with anyone
 * in it. URL: view, q, layout.
 */
export default function MyTeamPage() {
  const [f, setF] = useUrlFilters({ view: '', q: '', layout: 'table' });
  const [q] = useDebouncedValue(f.q, 250);
  const team = useQuery(() => peopleApi.myTeam({ ...(f.view ? { view: f.view } : {}), ...(q.trim() ? { q: q.trim() } : {}) }), [f.view, q]);
  const [open, setOpen] = useState(null);
  const [target, setTarget] = useState(null);
  const d = team.data;
  const rows = d?.people ?? [];
  const tree = f.layout === 'tree' ? teamTree(rows) : null;
  const depth = new Map((tree ?? []).map((x) => [x.person.id, x.depth]));
  const ordered = tree ? tree.map((x) => x.person) : rows;
  const views = teamViews(d?.counts);
  const view = f.view || d?.view || 'direct';
  return (
    <Stack gap="lg">
      <PageHeader title="My team" subtitle="The people you manage, how they are today, and requests you file for them." />
      {d?.manager ? (
        <ManagerCard m={d.manager} onOpen={() => setOpen(d.manager.id)} />
      ) : team.loading && !d ? (
        <Skeleton h={88} maw={520} />
      ) : null}
      <Group gap="sm" wrap="wrap" align="flex-end" justify="space-between">
        <Group gap="sm" wrap="wrap" align="flex-end">
          {views.length > 1 ? (
            <SegmentedControl
              data={views}
              value={views.some((v) => v.value === view) ? view : views[0]?.value}
              onChange={(v) => setF({ view: v })}
            />
          ) : null}
          <TextInput
            placeholder="Name, code or job title"
            aria-label="Search my team"
            leftSection={<IconSearch size={16} stroke={1.6} />}
            value={f.q}
            onChange={(e) => setF({ q: e.currentTarget.value })}
            w={{ base: '100%', xs: 260 }}
          />
        </Group>
        <SegmentedControl
          size="xs"
          data={[
            { value: 'table', label: 'Table' },
            { value: 'tree', label: 'Tree' },
          ]}
          value={f.layout}
          onChange={(v) => setF({ layout: v })}
        />
      </Group>
      <SectionTitle>{views.find((v) => v.value === view)?.label.replace(/ \d+$/, '') ?? 'Direct reports'}</SectionTitle>
      <DataTable
        rows={ordered}
        rowKey={(p) => p.id}
        loading={team.loading}
        error={team.error}
        onRetry={team.reload}
        emptyTitle={f.q.trim() ? 'Nobody matches that search' : 'Nobody here'}
        emptyHint={
          f.q.trim()
            ? 'Try a shorter name.'
            : view === 'proxied'
              ? 'HR names the people you file requests for, on their Workforce tab.'
              : 'People appear here when their current assignment puts them in your team.'
        }
        columns={[
          {
            key: 'name',
            header: 'Employee',
            render: (p) => (
              <Group gap="sm" wrap="nowrap" style={{ paddingLeft: (depth.get(p.id) ?? 0) * 20 }}>
                <PersonAvatar id={p.id} name={p.name_en} hasAvatar={p.has_avatar} size={28} aria-hidden />
                <Box style={{ minWidth: 0 }}>
                  <Anchor component="button" type="button" size="sm" fw={500} onClick={() => setOpen(p.id)}>
                    {p.name_en}
                  </Anchor>
                  <Text size="xs" c="dimmed">
                    {p.emp_code}
                  </Text>
                </Box>
              </Group>
            ),
          },
          { key: 'job', header: 'Job title', render: (p) => p.designation ?? '—' },
          { key: 'unit', header: 'Department', render: (p) => p.unit_name ?? '—' },
          { key: 'branch', header: 'Branch', render: (p) => p.branch_name ?? '—' },
          {
            key: 'today',
            header: 'Today',
            render: (p) =>
              p.today_status ? (
                <StatusBadge
                  status={liveStatus(p.today_status, { date: d.date, today: d.date, firstIn: p.first_in, lastOut: p.last_out })}
                />
              ) : (
                <Text size="sm" c="dimmed">
                  Not in yet
                </Text>
              ),
          },
          { key: 'phone', header: 'Phone', render: (p) => p.work_phone ?? '—' },
          { key: 'email', header: 'E-mail', render: (p) => p.work_email ?? '—' },
          {
            key: 'act',
            header: '',
            align: 'right',
            render: (p) => <RequestForMenu person={p} onPick={(person, kind) => setTarget({ person, kind })} />,
          },
        ]}
      />
      <RequestForWindows target={target} onClose={() => setTarget(null)} onDone={team.reload} />
      <PersonCardModal id={open} onClose={() => setOpen(null)} />
    </Stack>
  );
}
