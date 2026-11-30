import { Button, Chip, Group, Modal, NumberInput, SegmentedControl, Select, Stack, TagsInput, Text } from '@mantine/core';
import { IconSettings } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { people } from '../../api/people';
import { relations } from '../../api/relations';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { CategoryBadge } from '../../components/StatusBadge';
import { fmtAd, fmtGregorian, todayNpt } from '../../lib/format';
import { retirementNote } from '../../lib/labour';
import { LIST_DEFAULTS, LISTS, listQuery, listSummary, MONTH_PICKS } from '../../lib/milestones';
import { toast } from '../../lib/toast';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const KIND = {
  service: { label: 'Service anniversary' },
  contract_end: { label: 'Contract end' },
  retirement: { label: 'Retirement' },
  probation_end: { label: 'Probation end' },
  assignment_end: { label: 'Temporary role ends' },
  exit: { label: 'Leaving' },
};

function PolicyModal({ opened, onClose, policy, onSaved }) {
  const [p, setP] = useState(policy);
  const [busy, setBusy] = useState(false);
  // The Labour Act's age next to the company's (GET /relations/policy), loaded when the settings open.
  const rule = useQuery(() => (opened ? relations.policy() : Promise.resolve(null)), [opened]);
  const act = rule.data?.retirement ?? null;
  const statutory = act?.statutoryAge ?? null;
  useEffect(() => {
    setP(policy);
  }, [policy, opened]);
  if (!p) return null;
  const note = retirementNote(p.retirementAge, statutory);
  return (
    <Modal opened={opened} onClose={onClose} title="Milestone and relations settings" centered>
      <Stack>
        <NumberInput
          label="Retirement age"
          description={`Retirement date = date of birth plus this many years.${statutory != null ? ` The Labour Act sets ${statutory} (Sec 147).` : ''}`}
          min={40}
          max={80}
          value={p.retirementAge}
          onChange={(v) => setP({ ...p, retirementAge: Number(v) || (statutory ?? 58) })}
        />
        {note ? (
          <Text size="sm" c="orange">
            {note}
          </Text>
        ) : null}
        {act?.confirm ? (
          <Text size="xs" c="dimmed">
            To confirm with a labour lawyer: {act.confirm}
          </Text>
        ) : null}
        <TagsInput
          label="Service years to celebrate"
          description="Type a number and press Enter."
          value={p.serviceYears.map(String)}
          onChange={(v) => setP({ ...p, serviceYears: v.map(Number).filter((n) => Number.isInteger(n) && n > 0 && n <= 60) })}
        />
        <NumberInput
          label="Days to appeal a grievance decision"
          min={1}
          max={90}
          value={p.appealDays}
          onChange={(v) => setP({ ...p, appealDays: Number(v) || 15 })}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button
            loading={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await relations.savePolicy(p);
                toast.ok('Saved.');
                onSaved();
                onClose();
              } catch (e) {
                toast.err(e);
              } finally {
                setBusy(false);
              }
            }}
          >
            Save
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

const DAYS = ['30', '60', '180', '366'];
const KPI_HELP = {
  service: 'Work anniversaries in this period, for the service years chosen in Settings.',
  contract_end: 'Fixed-term contracts that end in this period.',
  retirement: 'People who reach the retirement age in this period, and anyone still employed past it.',
  exit: 'People whose last working day falls in this period.',
};

const whoCell = (canOpen) => (r) => {
  const who = (
    <>
      <Text size="sm">{r.name}</Text>
      <Text size="xs" c="dimmed" className="num">
        {r.empCode}
      </Text>
    </>
  );
  return canOpen(`/employees/${r.employeeId}`) ? (
    <Link to={`/employees/${r.employeeId}`} style={{ color: 'inherit' }}>
      {who}
    </Link>
  ) : (
    who
  );
};

const dateCell = (iso) =>
  iso ? (
    <div className="num">
      <Text size="sm">{fmtAd(iso)}</Text>
      <Text size="xs" c="dimmed">
        {fmtGregorian(iso)}
      </Text>
    </div>
  ) : (
    '—'
  );

/**
 * One of Rigo's Employee Milestone lists (CH-17): expired and expiring contracts, retirements and service milestones,
 * filtered by branch and department, with Rigo's columns and a download of the same rows.
 */
function MilestoneList({ list, f, setFilters }) {
  const canOpen = useCanOpen();
  const query = listQuery(list, f);
  const key = JSON.stringify(query);
  const q = useQuery(() => relations.milestoneList(query), [key]);
  const structure = useQuery(() => people.structure(), []);
  const rows = q.data?.milestones ?? [];
  const range = list === 'service' && !!query.monthsTo;
  return (
    <Stack gap="md">
      <Group gap="sm" wrap="wrap" align="flex-end">
        {list !== 'expired_contract' && !range ? (
          <NumberInput
            label="Within days"
            aria-label="Within days"
            min={1}
            max={3660}
            w={130}
            value={Number(f.within) || 30}
            onChange={(v) => setFilters({ within: String(Number(v) || 30) })}
          />
        ) : null}
        {list === 'service' ? (
          <>
            <div>
              <Text size="sm" fw={500} mb={4}>
                Months of service
              </Text>
              <Chip.Group value={query.monthsTo ? '' : String(query.months)} onChange={(v) => setFilters({ months: v, monthsTo: '' })}>
                <Group gap={6}>
                  {MONTH_PICKS.map((m) => (
                    <Chip key={m} value={m} size="sm">
                      {m === '12' ? '12 months' : `${m} ${m === '1' ? 'month' : 'months'}`}
                    </Chip>
                  ))}
                </Group>
              </Chip.Group>
            </div>
            <NumberInput
              label="From months"
              min={1}
              max={600}
              w={120}
              value={Number(f.months) || 6}
              onChange={(v) => setFilters({ months: String(Number(v) || 1) })}
            />
            <NumberInput
              label="To months"
              description="For a range of service today"
              min={1}
              max={600}
              w={150}
              value={f.monthsTo === '' ? '' : Number(f.monthsTo)}
              onChange={(v) => setFilters({ monthsTo: v === '' ? '' : String(Number(v) || '') })}
            />
          </>
        ) : null}
        <Select
          label="Branch"
          placeholder="All branches"
          clearable
          searchable
          w={200}
          value={f.branchId || null}
          onChange={(v) => setFilters({ branchId: v ?? '' })}
          data={(structure.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
        />
        <Select
          label="Department"
          placeholder="All departments"
          clearable
          searchable
          w={220}
          value={f.orgUnitId || null}
          onChange={(v) => setFilters({ orgUnitId: v ?? '' })}
          data={(structure.data?.units ?? []).map((u) => ({ value: u.id, label: u.name_en }))}
        />
        {q.data ? (
          <Text size="sm" c="dimmed" ml="auto" className="num">
            {listSummary(list, query)}: {rows.length}
          </Text>
        ) : null}
      </Group>
      <DataTable
        rows={rows}
        rowKey={(r) => `${r.kind}:${r.employeeId}:${r.date}`}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        columnsId={`milestones-${list}`}
        // The download is the same list from the server, with the same filters (CH-17).
        exportCsv={{ filename: `milestones-${list}`, onExport: () => relations.milestonesCsv(query) }}
        emptyTitle="Nobody on this list"
        emptyHint={`${listSummary(list, query)}: none found. Try a longer period or another branch or department.`}
        columns={[
          { key: 'name', header: 'Name', render: whoCell(canOpen), sortValue: (r) => r.name },
          { key: 'branch', header: 'Branch', render: (r) => r.branch ?? '—', sortValue: (r) => r.branch ?? '' },
          { key: 'department', header: 'Department', render: (r) => r.department ?? '—', sortValue: (r) => r.department ?? '' },
          { key: 'level', header: 'Level', render: (r) => r.level ?? '—', sortValue: (r) => r.level ?? '' },
          { key: 'jobTitle', header: 'Job title', render: (r) => r.jobTitle ?? '—', sortValue: (r) => r.jobTitle ?? '' },
          { key: 'jobStatus', header: 'Status', render: (r) => r.jobStatus ?? '—', sortValue: (r) => r.jobStatus ?? '' },
          { key: 'joinDate', header: 'Join date', nowrap: true, render: (r) => dateCell(r.joinDate), sortValue: (r) => r.joinDate ?? '' },
          {
            key: 'contractStart',
            header: 'Contract start',
            nowrap: true,
            render: (r) => dateCell(r.contractStart),
            sortValue: (r) => r.contractStart ?? '',
          },
          {
            key: 'contractEnd',
            header: 'Contract end',
            nowrap: true,
            render: (r) => dateCell(r.contractEnd),
            sortValue: (r) => r.contractEnd ?? '',
          },
          ...(list === 'retirement' || list === 'service'
            ? [
                {
                  key: 'date',
                  header: list === 'retirement' ? 'Retirement date' : 'Milestone date',
                  nowrap: true,
                  render: (r) => dateCell(r.date),
                  sortValue: (r) => r.date,
                },
              ]
            : []),
          {
            key: 'servicePeriod',
            header: 'Service period',
            nowrap: true,
            render: (r) => <span className="num">{r.servicePeriodText || '—'}</span>,
          },
        ]}
      />
    </Stack>
  );
}

/** HR: what is coming up in people's careers: service anniversaries, contract ends, retirements, probation ends and exits. */
export default function MilestonesPage() {
  // The period and the kind are in the URL, so a count opens the list already filtered (audit 03 §4). `list` picks one
  // of Rigo's lists (CH-17); without it, every upcoming date.
  const [f, setFilters] = useUrlFilters({ days: '60', kind: '', list: '', ...LIST_DEFAULTS });
  const list = LISTS.some((l) => l.value === f.list) ? f.list : '';
  const days = DAYS.includes(f.days) ? f.days : '60';
  const kind = KIND[f.kind] ? f.kind : '';
  const q = useQuery(() => relations.milestones(Number(days)), [days], { enabled: !list });
  const [editing, setEditing] = useState(false);
  const canOpen = useCanOpen();
  const all = q.data?.milestones ?? [];
  const shown = kind ? all.filter((m) => m.kind === kind) : all;
  const count = (k) => all.filter((m) => m.kind === k).length;
  const toggle = (k) => setFilters({ kind: kind === k ? '' : k });
  const today = todayNpt();
  const stat = (key, label) => ({
    key,
    label,
    value: count(key),
    help: KPI_HELP[key],
    ...(count(key) || kind === key ? { onClick: () => toggle(key), active: kind === key } : {}),
  });
  return (
    <Stack gap="lg">
      <PageHeader
        title="Milestones"
        subtitle="Upcoming dates to plan for. HR and the manager get a reminder 30 and 7 days before a contract end or retirement, and on service anniversaries."
        actions={
          <>
            {list ? null : (
              <SegmentedControl
                value={days}
                onChange={(v) => setFilters({ days: v })}
                aria-label="Period"
                data={[
                  { value: '30', label: '30 days' },
                  { value: '60', label: '60 days' },
                  { value: '180', label: '6 months' },
                  { value: '366', label: '1 year' },
                ]}
              />
            )}
            <Button variant="default" leftSection={<IconSettings size={16} stroke={1.6} />} onClick={() => setEditing(true)}>
              Settings
            </Button>
          </>
        }
      />
      <SegmentedControl
        value={list}
        onChange={(v) => setFilters({ list: v })}
        aria-label="Milestone list"
        style={{ alignSelf: 'flex-start', maxWidth: '100%', overflowX: 'auto' }}
        data={[{ value: '', label: 'Upcoming' }, ...LISTS]}
      />
      {list ? <MilestoneList list={list} f={f} setFilters={setFilters} /> : null}
      {list ? null : (
        <>
          {q.data ? (
            <StatStrip
              label="Milestones in this period"
              stats={[
                stat('service', 'Service anniversaries'),
                stat('contract_end', 'Contracts ending'),
                stat('retirement', 'Retirements'),
                stat('exit', 'Leaving'),
              ]}
            />
          ) : null}
          <Group gap="sm" wrap="wrap">
            <Select
              placeholder="All milestones"
              aria-label="Kind of milestone"
              clearable
              w={220}
              value={kind || null}
              onChange={(v) => setFilters({ kind: v ?? '' })}
              data={Object.entries(KIND).map(([value, k]) => ({ value, label: k.label }))}
            />
            {q.data ? (
              <Text size="sm" c="dimmed" ml="auto" className="num">
                {shown.length} {shown.length === 1 ? 'date' : 'dates'}
              </Text>
            ) : null}
          </Group>
          <DataTable
            rows={shown}
            rowKey={(r) => `${r.kind}:${r.employeeId}:${r.date}`}
            loading={q.loading}
            error={q.error}
            onRetry={() => void q.reload()}
            emptyTitle={kind ? `No ${KIND[kind].label.toLowerCase()} dates in this period` : 'Nothing coming up'}
            emptyHint={
              kind
                ? 'Pick a longer period or another kind of milestone.'
                : "Set contract end dates on the employee's Relations tab; retirements come from the date of birth."
            }
            {...(kind ? { emptyAction: { label: 'Show every milestone', onClick: () => setFilters({ kind: '' }) } } : {})}
            columns={[
              {
                key: 'd',
                header: 'Date',
                nowrap: true,
                render: (r) => (
                  <Text size="sm" className="num" {...(r.date < today ? { c: 'red' } : {})}>
                    {fmtAd(r.date)}
                  </Text>
                ),
              },
              {
                key: 'k',
                header: 'What',
                render: (r) => <CategoryBadge>{KIND[r.kind]?.label ?? r.kind}</CategoryBadge>,
              },
              {
                key: 'e',
                header: 'Employee',
                render: (r) => {
                  const who = (
                    <>
                      <Text size="sm">{r.name}</Text>
                      <Text size="xs" c="dimmed">
                        {r.empCode}
                      </Text>
                    </>
                  );
                  return canOpen(`/employees/${r.employeeId}`) ? (
                    <Link to={`/employees/${r.employeeId}`} style={{ color: 'inherit' }}>
                      {who}
                    </Link>
                  ) : (
                    who
                  );
                },
              },
              { key: 't', header: 'Detail', render: (r) => r.detail },
            ]}
          />
        </>
      )}
      <PolicyModal
        opened={editing}
        onClose={() => setEditing(false)}
        policy={q.data?.policy ?? null}
        onSaved={() => {
          void q.reload();
        }}
      />
    </Stack>
  );
}
