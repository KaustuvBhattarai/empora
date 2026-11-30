import { Button, Group, Stack, Text } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconPlane, IconPlus } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { expenses as api } from '../../api/expenses';
import { DataTable } from '../../components/DataTable';
import { EmptyState } from '../../components/EmptyState';
import { StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { todayNpt } from '../../lib/format';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { DEST_LABEL, money, span, TravelForm, TripBadge, TripDrawer } from './shared';

/** The trips behind each headline number (`filter` in the URL). */
const FILTERS = {
  upcoming: {
    label: 'upcoming',
    test: (t, today) => (t.status === 'approved' || t.status === 'pending') && t.fromDate > today,
  },
  settle: { label: 'to settle', test: (t, today) => t.status === 'approved' && t.fromDate <= today },
  advance: {
    label: 'with an advance not yet settled',
    test: (t) => t.advanceStatus !== 'none' && (t.status === 'approved' || t.status === 'settling'),
  },
};

/** Employee travel: request a trip with its daily allowance and advance, then settle it with the bills afterwards. */
export default function MyTravelPage() {
  const policy = useQuery(() => api.policy(), []);
  const q = useQuery(() => api.trips({ scope: 'own' }), []);
  const [{ filter, request }, setFilters] = useUrlFilters({ filter: '', request: false });
  const [form, setForm] = useState(false);
  // ?request=true (Home's quick request, CH-25) opens the request form straight away.
  useEffect(() => {
    if (!request) return;
    setForm(true);
    setFilters({ request: false });
  }, [request]); // eslint-disable-line react-hooks/exhaustive-deps
  const [open, setOpen] = useState(null);
  const rows = q.data?.trips ?? [];
  const today = todayNpt();
  const toSettle = rows.filter((t) => FILTERS.settle.test(t, today));
  const upcoming = rows.filter((t) => FILTERS.upcoming.test(t, today));
  const withAdvance = rows.filter((t) => FILTERS.advance.test(t, today));
  const advanceOut = withAdvance.reduce((a, t) => a + Number(t.advanceApproved ?? 0), 0);
  const current = FILTERS[filter];
  const shown = current ? rows.filter((t) => current.test(t, today)) : rows;
  const toggle = (value) => setFilters({ filter: filter === value ? '' : value });
  const showAll = () => setFilters({ filter: '' });

  return (
    <Stack gap="lg">
      <PageHeader
        title="Travel"
        subtitle="Ask before you travel. The daily allowance follows your grade and destination; settle the trip with your bills when you are back."
        actions={
          <Button leftSection={<IconPlus size={16} />} onClick={() => setForm(true)} disabled={!policy.data}>
            Request travel
          </Button>
        }
      />
      <StatStrip
        label="Your trips"
        stats={[
          {
            key: 'u',
            label: 'Upcoming trips',
            value: upcoming.length,
            help: 'Trips that start after today and are approved or still waiting for approval.',
            onClick: () => toggle('upcoming'),
            active: filter === 'upcoming',
          },
          {
            key: 's',
            label: 'To settle',
            value: toSettle.length,
            help: 'Approved trips that have started. Open each one and add your bills to settle it.',
            onClick: () => toggle('settle'),
            active: filter === 'settle',
            ...(toSettle.length ? { tone: 'warn', hint: 'Open the trip and add your bills' } : {}),
          },
          {
            key: 'a',
            label: 'Advance not yet settled',
            value: money(advanceOut),
            hint: withAdvance.length ? `${withAdvance.length} ${withAdvance.length === 1 ? 'trip' : 'trips'}` : undefined,
            help: 'The approved advance of your trips that are approved or have a settlement waiting, so not settled yet.',
            onClick: () => toggle('advance'),
            active: filter === 'advance',
          },
        ]}
      />
      {current && rows.length ? (
        <Group gap="xs" wrap="wrap">
          <Text size="sm" c="dimmed">
            Showing {shown.length} {shown.length === 1 ? 'trip' : 'trips'} {current.label}.
          </Text>
          <Button variant="subtle" size="compact-sm" onClick={showAll}>
            Show all trips
          </Button>
        </Group>
      ) : null}
      {!q.loading && !q.error && rows.length === 0 ? (
        <EmptyState
          icon={<IconPlane size={20} stroke={1.6} />}
          title="No trips yet"
          hint="Travelling for work? Request it here to get the daily allowance and, if you need it, an advance."
          {...(policy.data ? { action: { label: 'Request travel', onClick: () => setForm(true) } } : {})}
        />
      ) : (
        <DataTable
          rows={shown}
          rowKey={(t) => t.id}
          loading={q.loading}
          error={q.error}
          onRetry={() => void q.reload()}
          onRowClick={(t) => setOpen(t.id)}
          rowLabel={(t) => `Open the trip to ${t.destination}`}
          highlight={(t) => FILTERS.settle.test(t, today)}
          emptyTitle={`No trips ${current?.label ?? 'here'}`}
          emptyAction={{ label: 'Show all trips', onClick: showAll, variant: 'default' }}
          columns={[
            {
              key: 'd',
              header: 'Trip',
              render: (t) => (
                <>
                  <Text size="sm" fw={500}>
                    {t.destination}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {DEST_LABEL[t.destinationCategory]} · {span(t.fromDate, t.toDate)}
                  </Text>
                </>
              ),
            },
            {
              key: 'a',
              header: 'Allowance',
              align: 'right',
              nowrap: true,
              render: (t) => <span className="num">{money(t.daAmount)}</span>,
            },
            {
              key: 'v',
              header: 'Advance',
              align: 'right',
              nowrap: true,
              render: (t) => (
                <span className="num">{Number(t.advanceRequested) > 0 ? money(t.advanceApproved ?? t.advanceRequested) : '—'}</span>
              ),
            },
            { key: 's', header: 'Status', render: (t) => <TripBadge status={t.status} /> },
          ]}
        />
      )}
      <Drawer opened={form} onClose={() => setForm(false)} position="right" size="lg" title={<Text fw={600}>Request travel</Text>}>
        {form && policy.data ? (
          <TravelForm
            policy={policy.data}
            onDone={(id) => {
              setForm(false);
              void q.reload();
              setOpen(id);
            }}
          />
        ) : null}
      </Drawer>
      <TripDrawer id={open} onClose={() => setOpen(null)} onChanged={() => void q.reload()} />
    </Stack>
  );
}
