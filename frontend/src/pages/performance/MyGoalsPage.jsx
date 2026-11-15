import { Button, Group, Modal, NumberInput, SegmentedControl, Select, SimpleGrid, Stack, Text } from '@mantine/core';
import { IconBooks, IconPlus, IconTargetArrow } from '@tabler/icons-react';
import { useState } from 'react';
import { performance as perfApi } from '../../api/performance';
import { DateField } from '../../components/BsDatePicker';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, LoadingState } from '../../components/feedback';
import { StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { GoalCard, GoalDetail, GoalDrawer, ICON } from './parts';

/** Which goals the list shows (`status` in the URL). */
const STATUS_TEST = {
  open: (g) => g.status === 'active' || g.status === 'draft',
  active: (g) => g.status === 'active',
  all: (g) => g.status !== 'cancelled',
};

/** My goals and the company and department goals they can support. */
export default function MyGoalsPage() {
  const [f, setFilters] = useUrlFilters({ view: 'mine', status: 'open' });
  const view = f.view === 'company' ? 'company' : 'mine';
  const status = STATUS_TEST[f.status] ? f.status : 'open';
  const q = useQuery(() => perfApi.goals({ scope: view }), [view]);
  const [create, setCreate] = useState(false);
  const [openId, setOpenId] = useState(null);
  const [lib, setLib] = useState(false);
  const all = q.data?.goals ?? [];
  const goals = all.filter(STATUS_TEST[status]);
  const mine = view === 'mine' ? all.filter(STATUS_TEST.active) : [];
  const avg = mine.length ? Math.round(mine.reduce((s, g) => s + Number(g.progress), 0) / mine.length) : 0;
  const weight = mine.reduce((s, g) => s + Number(g.weight), 0);
  // Every number is about the active goals: clicking one lists them, clicking again goes back to all open goals.
  const showActive = () => setFilters({ status: status === 'active' ? 'open' : 'active' });

  return (
    <Stack gap="lg">
      <PageHeader
        title="Goals"
        subtitle="Set goals with measurable key results and check in as you go. Your manager sees your goals and updates."
        actions={
          <Group gap="xs" wrap="wrap">
            <SegmentedControl
              size="xs"
              value={view}
              onChange={(v) => setFilters({ view: v })}
              aria-label="Whose goals"
              data={[
                { value: 'mine', label: 'My goals' },
                { value: 'company', label: 'Company goals' },
              ]}
            />
            <SegmentedControl
              size="xs"
              value={status}
              onChange={(v) => setFilters({ status: v })}
              aria-label="Which goals"
              data={[
                { value: 'open', label: 'Open' },
                { value: 'active', label: 'Active' },
                { value: 'all', label: 'All' },
              ]}
            />
            {view === 'mine' ? (
              <>
                <Button size="xs" variant="default" leftSection={<IconBooks {...ICON} />} onClick={() => setLib(true)}>
                  From KPI library
                </Button>
                <Button size="xs" leftSection={<IconPlus {...ICON} />} onClick={() => setCreate(true)}>
                  New goal
                </Button>
              </>
            ) : null}
          </Group>
        }
      />
      {view === 'mine' && mine.length ? (
        <StatStrip
          label="Your active goals"
          stats={[
            {
              key: 'n',
              label: 'Active goals',
              value: mine.length,
              help: 'Your goals that are under way: not drafts, completed or cancelled. Click to list them.',
              onClick: showActive,
              active: status === 'active',
            },
            {
              key: 'p',
              label: 'Average progress',
              value: `${avg}%`,
              help: `The average progress of your ${mine.length} active ${mine.length === 1 ? 'goal' : 'goals'}.`,
              onClick: showActive,
              active: status === 'active',
            },
            {
              key: 'w',
              label: 'Total weight',
              value: `${weight}%`,
              help: 'The weights of your active goals added up. Your review scores each goal by its weight.',
              onClick: showActive,
              active: status === 'active',
              ...(weight > 0 && weight !== 100 ? { hint: 'Weights usually add up to 100%', tone: 'warn' } : {}),
            },
          ]}
        />
      ) : null}
      {q.error ? (
        <ErrorState error={q.error} title="Your goals could not be loaded" onRetry={() => void q.reload()} />
      ) : q.loading && !q.data ? (
        <LoadingState label="Loading goals" lines={3} height={120} />
      ) : goals.length === 0 ? (
        all.length && status !== 'all' ? (
          <EmptyState
            icon={<IconTargetArrow size={20} stroke={1.6} />}
            title={status === 'active' ? 'No active goals' : 'No open goals'}
            hint="Completed goals are under All."
            action={{ label: 'Show all goals', onClick: () => setFilters({ status: 'all' }), variant: 'default' }}
          />
        ) : (
          <EmptyState
            icon={<IconTargetArrow size={20} stroke={1.6} />}
            title={view === 'mine' ? 'No goals yet' : 'No company goals yet'}
            hint={
              view === 'mine'
                ? 'Write two to five goals for this year, each with a way to measure it.'
                : 'HR publishes company and department goals here.'
            }
            {...(view === 'mine' ? { action: { label: 'New goal', onClick: () => setCreate(true) } } : {})}
          />
        )
      ) : (
        <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
          {goals.map((g) => (
            <GoalCard key={g.id} g={g} onOpen={(x) => setOpenId(x.id)} />
          ))}
        </SimpleGrid>
      )}
      <GoalDrawer opened={create} onClose={() => setCreate(false)} onSaved={() => void q.reload()} />
      <GoalDetail goalId={openId} onClose={() => setOpenId(null)} onChanged={() => void q.reload()} />
      <KpiLibraryModal opened={lib} onClose={() => setLib(false)} onAdded={() => void q.reload()} />
    </Stack>
  );
}

/** Pick a KPI from HR's library and turn it into a goal. */
export function KpiLibraryModal({ opened, onClose, onAdded, employeeId }) {
  const q = useQuery(() => perfApi.kpis(), [opened], { enabled: opened });
  const [kpiId, setKpiId] = useState(null);
  const [target, setTarget] = useState('');
  const [weight, setWeight] = useState('');
  const [due, setDue] = useState(null);
  const [busy, setBusy] = useState(false);
  const kpi = q.data?.kpis.find((k) => k.id === kpiId);
  const add = async () => {
    if (!kpiId) return;
    setBusy(true);
    try {
      await perfApi.applyKpi(kpiId, {
        ...(employeeId ? { employeeId } : {}),
        ...(target !== '' ? { target } : {}),
        weight: weight === '' ? 0 : weight,
        dueDate: due,
      });
      toast.ok('Goal added.');
      setKpiId(null);
      onAdded();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title="Add from the KPI library">
      <Stack gap="sm">
        {q.data && q.data.kpis.length === 0 ? (
          <Text size="sm" c="dimmed">
            HR has not added KPIs yet.
          </Text>
        ) : (
          <Select
            label="KPI"
            searchable
            value={kpiId}
            onChange={(v) => {
              setKpiId(v);
              setTarget('');
            }}
            data={(q.data?.kpis ?? []).map((k) => ({ value: k.id, label: `${k.title}${k.designation ? ` (${k.designation})` : ''}` }))}
          />
        )}
        {kpi?.description ? (
          <Text size="sm" c="dimmed">
            {kpi.description}
          </Text>
        ) : null}
        <SimpleGrid cols={2}>
          <NumberInput
            label="Target"
            placeholder={kpi ? String(Number(kpi.default_target)) : ''}
            value={target}
            onChange={(v) => setTarget(v === '' ? '' : Number(v))}
          />
          <NumberInput label="Weight (%)" min={0} max={100} value={weight} onChange={(v) => setWeight(v === '' ? '' : Number(v))} />
        </SimpleGrid>
        <DateField label="Due date" value={due} onChange={setDue} />
        <Group justify="flex-end">
          <Button onClick={add} loading={busy} disabled={!kpiId}>
            Add goal
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
