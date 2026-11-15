import { Button, Group, Modal, NumberInput, SegmentedControl, Select, Stack, TagsInput, Text } from '@mantine/core';
import { IconSettings } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { relations } from '../../api/relations';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { CategoryBadge } from '../../components/StatusBadge';
import { fmtAd, todayNpt } from '../../lib/format';
import { retirementNote } from '../../lib/labour';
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

/** HR: what is coming up in people's careers: service anniversaries, contract ends, retirements, probation ends and exits. */
export default function MilestonesPage() {
  // The period and the kind are in the URL, so a count opens the list already filtered (audit 03 §4).
  const [f, setFilters] = useUrlFilters({ days: '60', kind: '' });
  const days = DAYS.includes(f.days) ? f.days : '60';
  const kind = KIND[f.kind] ? f.kind : '';
  const q = useQuery(() => relations.milestones(Number(days)), [days]);
  const [editing, setEditing] = useState(false);
  const canOpen = useCanOpen();
  const all = q.data?.milestones ?? [];
  const list = kind ? all.filter((m) => m.kind === kind) : all;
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
            <Button variant="default" leftSection={<IconSettings size={16} stroke={1.6} />} onClick={() => setEditing(true)}>
              Settings
            </Button>
          </>
        }
      />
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
            {list.length} {list.length === 1 ? 'date' : 'dates'}
          </Text>
        ) : null}
      </Group>
      <DataTable
        rows={list}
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
