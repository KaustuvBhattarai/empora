import { Anchor, Button, Group, Paper, SegmentedControl, Select, SimpleGrid, Stack, Table, Tabs, Text } from '@mantine/core';
import { IconDownload } from '@tabler/icons-react';
import { useState } from 'react';
import { Drawer } from '@/components/Panel';
import { engage } from '../../api/engage';
import { insights } from '../../api/insights';
import { DateField } from '../../components/BsDatePicker';
import { ErrorState } from '../../components/feedback';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { fmtDate } from '../../lib/format';
import { csvText, saveText } from '../../lib/table';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const PERIODS = [
  { value: '7d', label: 'Last 7 days' },
  { value: 'week', label: 'This week' },
  { value: 'month', label: 'This month' },
  { value: 'year', label: 'This year' },
  { value: 'lastyear', label: 'Last year' },
];

function Ranked({ title, rows, onPick }) {
  return (
    <div>
      <Text size="xs" c="dimmed" fw={600} mb={4}>
        {title}
      </Text>
      {rows.length ? (
        <Table verticalSpacing={4}>
          <Table.Tbody>
            {rows.map((p, i) => (
              <Table.Tr key={p.employeeId}>
                <Table.Td w={28} c="dimmed">
                  {i + 1}
                </Table.Td>
                <Table.Td>
                  <Anchor component="button" size="sm" onClick={() => onPick(p)}>
                    {p.name}
                  </Anchor>
                </Table.Td>
                <Table.Td ta="right">{p.count}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      ) : (
        <Text size="sm" c="dimmed">
          No one yet.
        </Text>
      )}
    </div>
  );
}

/** The rows of the Top Rank screen as a CSV: the same numbers, in the same order. */
function topRankCsv(d) {
  const rows = [];
  const add = (section, value, list) => list.forEach((p, i) => rows.push([section, value, i + 1, p.name, p.empCode, p.count]));
  add('Received', 'All values', d.received);
  add('Given', 'All values', d.given);
  for (const v of d.values) {
    add('Received', v.name, v.received);
    add('Given', v.name, v.given);
  }
  add('Trending (last 7 days)', 'All values', d.trending);
  add('Legends (all time)', 'All values', d.legends);
  return csvText(['Section', 'Value', 'Rank', 'Employee', 'Code', 'Count'], rows);
}

function PersonDrawer({ who, period, onClose }) {
  const q = useQuery(() => (who ? engage.vibesPerson(who.employeeId, { period }) : Promise.resolve(null)), [who?.employeeId, period]);
  const d = q.data;
  return (
    <Drawer opened={!!who} onClose={onClose} title={who?.name ?? ''} size="lg">
      {d ? (
        <Stack>
          <Text size="sm" c="dimmed">
            {`${PERIODS.find((p) => p.value === d.period)?.label}: ${d.received} received, ${d.given} given`}
          </Text>
          <Table>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Value</Table.Th>
                <Table.Th ta="right">Received</Table.Th>
                <Table.Th ta="right">Given</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {d.byValue.map((v) => (
                <Table.Tr key={v.id}>
                  <Table.Td>{`${v.emoji} ${v.name}`}</Table.Td>
                  <Table.Td ta="right">{v.received}</Table.Td>
                  <Table.Td ta="right">{v.given}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
          <Group justify="space-between">
            <Text fw={600} size="sm">
              Kudos received
            </Text>
            <Button
              size="xs"
              variant="default"
              leftSection={<IconDownload size={14} />}
              onClick={() =>
                saveText(
                  `vibes-${d.employee.empCode}-${d.period}.csv`,
                  csvText(
                    ['Date', 'From', 'Value', 'Message'],
                    d.kudos.map((k) => [String(k.createdAt).slice(0, 10), k.from, k.value ?? '', k.message]),
                  ),
                )
              }
            >
              CSV
            </Button>
          </Group>
          {d.kudos.map((k) => (
            <Paper key={k.id} withBorder p="sm" radius="md">
              <Text size="xs" c="dimmed">
                {`${fmtDate(String(k.createdAt).slice(0, 10))} · from ${k.from}${k.value ? ` · ${k.value}` : ''}`}
              </Text>
              <Text size="sm">{k.message}</Text>
            </Paper>
          ))}
        </Stack>
      ) : null}
    </Drawer>
  );
}

function TopRank({ f, setFilters, opts }) {
  const period = PERIODS.some((p) => p.value === f.period) ? f.period : 'month';
  const q = { period, ...(f.branch ? { branchId: f.branch } : {}), ...(f.unit ? { orgUnitId: f.unit } : {}) };
  const data = useQuery(() => engage.vibes(q), [JSON.stringify(q)]);
  const [who, setWho] = useState(null);
  const d = data.data;
  return (
    <Stack gap="lg">
      <Group gap="sm" align="flex-end" wrap="wrap">
        <SegmentedControl size="xs" value={period} onChange={(v) => setFilters({ period: v })} data={PERIODS} />
        <Select
          size="xs"
          placeholder="All branches"
          clearable
          w={170}
          aria-label="Branch"
          value={f.branch || null}
          onChange={(v) => setFilters({ branch: v ?? '' })}
          data={(opts?.branches ?? []).map((b) => ({ value: b.id, label: b.name }))}
        />
        <Select
          size="xs"
          placeholder="All departments"
          clearable
          searchable
          w={190}
          aria-label="Department"
          value={f.unit || null}
          onChange={(v) => setFilters({ unit: v ?? '' })}
          data={(opts?.orgUnits ?? []).map((u) => ({ value: u.id, label: u.name }))}
        />
        <Button
          size="xs"
          variant="default"
          ml="auto"
          leftSection={<IconDownload size={14} />}
          disabled={!d}
          onClick={() => saveText(`vibes-top-rank-${period}.csv`, topRankCsv(d))}
        >
          CSV
        </Button>
      </Group>
      {data.error ? <ErrorState title="Could not load the appreciations" error={data.error} onRetry={() => void data.reload()} /> : null}
      {d ? (
        <>
          <Text
            size="sm"
            c="dimmed"
          >{`${d.total} ${d.total === 1 ? 'appreciation' : 'appreciations'} from ${fmtDate(d.from)} to ${fmtDate(d.to)}`}</Text>
          <SimpleGrid cols={{ base: 2, sm: 3, md: 6 }}>
            {d.values.map((v) => (
              <Paper key={v.id} withBorder p="sm" radius="lg">
                <Text size="xs" c="dimmed">{`${v.emoji} ${v.name}`}</Text>
                <Text fz={24} fw={600}>
                  {v.count}
                </Text>
              </Paper>
            ))}
          </SimpleGrid>
          <SimpleGrid cols={{ base: 1, md: 3 }}>
            <Paper withBorder p="md" radius="lg">
              <Ranked title="Most appreciated" rows={d.received} onPick={setWho} />
            </Paper>
            <Paper withBorder p="md" radius="lg">
              <Ranked title="Trending: the last 7 days" rows={d.trending} onPick={setWho} />
            </Paper>
            <Paper withBorder p="md" radius="lg">
              <Ranked title="Legends: all time" rows={d.legends} onPick={setWho} />
            </Paper>
          </SimpleGrid>
          <SectionTitle hint="The top 10 received and given for each value in the period.">Top rank by value</SectionTitle>
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            {d.values.map((v) => (
              <Paper key={v.id} withBorder p="md" radius="lg">
                <Text fw={600} size="sm" mb="xs">{`${v.emoji} ${v.name}`}</Text>
                <SimpleGrid cols={2}>
                  <Ranked title="Received" rows={v.received} onPick={setWho} />
                  <Ranked title="Given" rows={v.given} onPick={setWho} />
                </SimpleGrid>
              </Paper>
            ))}
          </SimpleGrid>
        </>
      ) : null}
      <PersonDrawer who={who} period={period} onClose={() => setWho(null)} />
    </Stack>
  );
}

function Feeds({ f, setFilters, opts }) {
  const pending = f.view === 'pending';
  const q = {
    limit: 50,
    ...(pending ? { status: 'pending' } : {}),
    ...(f.from ? { from: f.from } : {}),
    ...(f.to ? { to: f.to } : {}),
    ...(f.value ? { valueId: f.value } : {}),
    ...(f.sender ? { senderId: f.sender } : {}),
    ...(f.receiver ? { receiverId: f.receiver } : {}),
    ...(f.branch ? { branchId: f.branch } : {}),
    ...(f.unit ? { orgUnitId: f.unit } : {}),
  };
  const list = useQuery(() => engage.kudos(q), [JSON.stringify(q)]);
  const people = useQuery(() => engage.colleagues(), []);
  const values = useQuery(() => engage.values(), []);
  const personData = (people.data?.colleagues ?? []).map((p) => ({ value: p.id, label: p.name }));
  const act = async (fn, ok) => {
    try {
      await fn();
      toast.ok(ok);
      await list.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack gap="md">
      <Group gap="sm" align="flex-end" wrap="wrap">
        <SegmentedControl
          size="xs"
          value={pending ? 'pending' : 'all'}
          onChange={(v) => setFilters({ view: v === 'pending' ? 'pending' : '' })}
          data={[
            { value: 'all', label: 'Feed' },
            { value: 'pending', label: 'Pending review' },
          ]}
        />
        <DateField size="xs" label="From" w={150} value={f.from || null} onChange={(v) => setFilters({ from: v ?? '' })} />
        <DateField size="xs" label="To" w={150} value={f.to || null} onChange={(v) => setFilters({ to: v ?? '' })} />
        <Select
          size="xs"
          label="Value"
          placeholder="All"
          clearable
          w={150}
          value={f.value || null}
          onChange={(v) => setFilters({ value: v ?? '' })}
          data={(values.data?.values ?? []).map((v) => ({ value: v.id, label: v.name }))}
        />
        <Select
          size="xs"
          label="From whom"
          placeholder="Anyone"
          clearable
          searchable
          w={170}
          value={f.sender || null}
          onChange={(v) => setFilters({ sender: v ?? '' })}
          data={personData}
        />
        <Select
          size="xs"
          label="To whom"
          placeholder="Anyone"
          clearable
          searchable
          w={170}
          value={f.receiver || null}
          onChange={(v) => setFilters({ receiver: v ?? '' })}
          data={personData}
        />
        <Select
          size="xs"
          label="Branch"
          placeholder="All"
          clearable
          w={150}
          value={f.branch || null}
          onChange={(v) => setFilters({ branch: v ?? '' })}
          data={(opts?.branches ?? []).map((b) => ({ value: b.id, label: b.name }))}
        />
      </Group>
      {list.error ? <ErrorState title="Could not load the appreciations" error={list.error} onRetry={() => void list.reload()} /> : null}
      {(list.data?.kudos ?? []).length === 0 && list.data ? (
        <Text size="sm" c="dimmed">
          {pending ? 'Nothing is waiting for review.' : 'No appreciations match.'}
        </Text>
      ) : null}
      {(list.data?.kudos ?? []).map((k) => (
        <Paper key={k.id} withBorder p="md" radius="lg">
          <Text size="xs" c="dimmed">
            {`${fmtDate(String(k.createdAt).slice(0, 10))} · ${k.giver.name} to ${k.recipients.map((r) => r.name).join(', ')}${k.value ? ` · ${k.value.emoji} ${k.value.name}` : ''}`}
          </Text>
          <Text size="sm" mt={4} style={{ whiteSpace: 'pre-wrap' }}>
            {k.message}
          </Text>
          {k.pending ? (
            <Group gap="xs" mt="sm">
              <Button size="xs" onClick={() => void act(() => engage.publishKudos(k.id), 'Published. They have been notified.')}>
                Publish
              </Button>
              <Button size="xs" variant="subtle" color="gray" onClick={() => void act(() => engage.deleteKudos(k.id), 'Removed.')}>
                Remove
              </Button>
            </Group>
          ) : null}
        </Paper>
      ))}
    </Stack>
  );
}

/**
 * Rigo's Employee Appreciations and Appreciation Feeds (EV-22), for HR: Top Rank by period with a tile and the top 10
 * per value, Trending and Legends, a person's view, CSV; the feed with filters and the custom kudos pending review.
 */
export default function RecognitionPage() {
  const [f, setFilters] = useUrlFilters({
    tab: 'rank',
    period: 'month',
    branch: '',
    unit: '',
    view: '',
    from: '',
    to: '',
    value: '',
    sender: '',
    receiver: '',
  });
  const opts = useQuery(() => insights.filters(), []);
  const tab = f.tab === 'feed' ? 'feed' : 'rank';
  return (
    <>
      <PageHeader title="Recognition" subtitle="Who is appreciated, for which values, and the kudos waiting for review." />
      <Tabs value={tab} onChange={(v) => setFilters({ tab: v ?? 'rank' })}>
        <Tabs.List mb="md">
          <Tabs.Tab value="rank">Top rank</Tabs.Tab>
          <Tabs.Tab value="feed">Appreciation feed</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="rank">{tab === 'rank' ? <TopRank f={f} setFilters={setFilters} opts={opts.data} /> : null}</Tabs.Panel>
        <Tabs.Panel value="feed">{tab === 'feed' ? <Feeds f={f} setFilters={setFilters} opts={opts.data} /> : null}</Tabs.Panel>
      </Tabs>
    </>
  );
}
