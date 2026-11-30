import { Button, Group, SegmentedControl, Stack, Text } from '@mantine/core';
import { IconDownload, IconPlane } from '@tabler/icons-react';
import { expenses as api } from '../../api/expenses';
import { useAuth } from '../../auth/AuthProvider';
import { DataTable } from '../../components/DataTable';
import { EmptyState } from '../../components/EmptyState';
import { StatStrip } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { fmtAd } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { DEST_LABEL, money, span, TripBadge, TripDrawer } from './shared';

/** Trips of the team (managers) or company (HR): approve trips and advances, then approve settlements. */
export default function TravelReviewPage() {
  const { hasRole } = useAuth();
  const hr = hasRole('hr');
  const [f, setFilters] = useUrlFilters({ filter: 'pending', advances: false, open: '' });
  const q = useQuery(() => api.trips({ scope: hr ? 'all' : 'team', ...(f.filter === 'all' ? {} : { status: f.filter }) }), [f.filter]);
  const adv = useQuery(() => (hr ? api.advances() : Promise.resolve(null)), []);
  const dash = useQuery(() => api.travelDashboard(), []);
  const setOpen = (id) => setFilters({ open: id ?? '' });
  const rows = q.data?.trips ?? [];
  const advRows = adv.data?.rows ?? [];
  const advanceTotal = advRows.reduce((a, r) => a + Number(r.advance ?? 0), 0);
  const showAdvances = hr && f.advances;
  const toggleAdvances = () => setFilters({ advances: !f.advances });
  const download = () => api.downloadReport('advances').catch((e) => toast.err(e, 'Download failed'));

  return (
    <Stack gap="lg">
      <PageHeader
        title="Travel"
        subtitle="Trips are approved by the manager and then HR. After the trip, the traveller settles it with bills; any unspent advance is recovered from salary."
        actions={
          <SegmentedControl
            size="xs"
            value={f.filter}
            onChange={(v) => setFilters({ filter: v, advances: false })}
            aria-label="Show trips"
            data={[
              { value: 'pending', label: 'To approve' },
              { value: 'approved', label: 'Approved' },
              { value: 'settling', label: 'Settlements' },
              { value: 'settled', label: 'Settled' },
              { value: 'all', label: 'All' },
            ]}
          />
        }
      />
      <TravelDashboard data={dash.data} onShow={(filter) => setFilters({ filter, advances: false })} />
      {hr ? (
        <StatStrip
          label="Travel advances"
          stats={[
            {
              key: 'a',
              label: 'Advances not yet settled',
              value: money(advanceTotal),
              help: 'The approved advance of every approved trip, or trip with a settlement waiting, whose advance is not settled yet.',
              onClick: toggleAdvances,
              active: f.advances,
            },
            {
              key: 'd',
              label: 'Trips with an open advance',
              value: advRows.length,
              help: 'Approved trips, or trips with a settlement waiting, that have an advance to be paid or settled.',
              onClick: toggleAdvances,
              active: f.advances,
            },
          ]}
        />
      ) : null}
      {showAdvances ? (
        <Stack gap="sm">
          <SectionTitle
            hint="The advance is settled when the traveller's settlement is approved; anything unspent is recovered from salary."
            actions={
              <Group gap="xs">
                <Button variant="default" size="xs" leftSection={<IconDownload size={14} />} onClick={download}>
                  Download list
                </Button>
                <Button variant="subtle" size="xs" onClick={() => setFilters({ advances: false })}>
                  Back to trips
                </Button>
              </Group>
            }
          >
            {`Trips with an open advance (${advRows.length})`}
          </SectionTitle>
          <DataTable
            rows={advRows}
            rowKey={(r) => r.id}
            loading={adv.loading}
            error={adv.error}
            onRetry={() => void adv.reload()}
            onRowClick={(r) => setOpen(r.id)}
            rowLabel={(r) => `Open the trip of ${r.employeeName} to ${r.destination}`}
            emptyTitle="No open advances"
            emptyHint="Advances appear here from approval until the trip is settled."
            columns={[
              {
                key: 'e',
                header: 'Employee',
                render: (r) => (
                  <>
                    <Text size="sm" fw={500}>
                      {r.employeeName}
                    </Text>
                    <Text size="xs" c="dimmed">
                      {r.empCode}
                    </Text>
                  </>
                ),
              },
              {
                key: 't',
                header: 'Trip',
                render: (r) => (
                  <>
                    <Text size="sm">{r.destination}</Text>
                    <Text size="xs" c="dimmed">
                      {span(r.fromDate, r.toDate)}
                    </Text>
                  </>
                ),
              },
              {
                key: 'v',
                header: 'Advance',
                align: 'right',
                nowrap: true,
                render: (r) => <span className="num">{money(r.advance)}</span>,
              },
              {
                key: 'p',
                header: 'Advance paid',
                render: (r) =>
                  r.advanceStatus === 'paid' ? (
                    <StatusPill tone="success">Paid</StatusPill>
                  ) : (
                    <StatusPill tone="warning">Not paid yet</StatusPill>
                  ),
              },
              { key: 's', header: 'Trip status', render: (r) => <TripBadge status={r.status} /> },
            ]}
          />
        </Stack>
      ) : !q.loading && !q.error && rows.length === 0 ? (
        <EmptyState
          icon={<IconPlane size={20} stroke={1.6} />}
          title={f.filter === 'pending' ? 'No trips waiting for a decision' : 'No trips here'}
          hint="Try another filter."
        />
      ) : (
        <DataTable
          rows={rows}
          rowKey={(t) => t.id}
          loading={q.loading}
          error={q.error}
          onRetry={() => void q.reload()}
          onRowClick={(t) => setOpen(t.id)}
          rowLabel={(t) => `Open the trip of ${t.employeeName} to ${t.destination}`}
          columns={[
            {
              key: 'e',
              header: 'Employee',
              render: (t) => (
                <>
                  <Text size="sm" fw={500}>
                    {t.employeeName}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {t.empCode}
                  </Text>
                </>
              ),
            },
            {
              key: 'd',
              header: 'Trip',
              render: (t) => (
                <>
                  <Text size="sm">{t.destination}</Text>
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
            {
              key: 's',
              header: 'Status',
              render: (t) => (
                <Group gap={6} wrap="wrap">
                  <TripBadge status={t.status} />
                  {t.settlement && t.status !== 'settled' && t.settlement.status === 'rejected' ? (
                    <Text size="xs" c="dimmed">
                      settlement returned
                    </Text>
                  ) : null}
                </Group>
              ),
            },
          ]}
        />
      )}
      <TripDrawer
        id={f.open || null}
        onClose={() => setOpen(null)}
        onChanged={() => {
          void q.reload();
          void adv.reload();
          void dash.reload();
        }}
      />
    </Stack>
  );
}

/** Trips waiting for a decision or a settlement, and the trips on now and coming up (national and international apart). */
function TravelDashboard({ data, onShow }) {
  if (!data) return null;
  const { current, scheduled } = data;
  const split = (g) => `${g.national} national · ${g.international} international`;
  const list = (title, group, emptyTitle, ongoing) => (
    <Stack gap="xs" style={{ flex: '1 1 340px', minWidth: 0 }}>
      <SectionTitle hint={split(group)}>{title}</SectionTitle>
      <DataTable
        rows={group.trips}
        rowKey={(t) => t.id}
        emptyTitle={emptyTitle}
        columns={[
          {
            key: 'e',
            header: 'Employee',
            minWidth: 150,
            render: (t) => (
              <>
                <Text size="sm" fw={500}>
                  {t.employeeName}
                </Text>
                <Text size="xs" c="dimmed">
                  {t.empCode}
                </Text>
              </>
            ),
          },
          {
            key: 'd',
            header: 'Destination',
            minWidth: 140,
            render: (t) => (
              <>
                <Text size="sm">{t.destination}</Text>
                <Text size="xs" c="dimmed">
                  {DEST_LABEL[t.destinationCategory]}
                </Text>
              </>
            ),
          },
          {
            key: 'w',
            header: ongoing ? 'Dates' : 'Starts',
            nowrap: true,
            render: (t) => (ongoing ? span(t.fromDate, t.toDate) : fmtAd(t.fromDate)),
          },
          ...(ongoing
            ? [
                {
                  key: 'v',
                  header: 'Advance',
                  align: 'right',
                  nowrap: true,
                  render: (t) => (
                    <span className="num">{Number(t.advanceRequested) > 0 ? money(t.advanceApproved ?? t.advanceRequested) : '—'}</span>
                  ),
                },
              ]
            : []),
        ]}
      />
    </Stack>
  );
  return (
    <Stack gap="lg">
      <StatStrip
        label="Travel at a glance"
        stats={[
          {
            key: 'r',
            label: 'Travel requests waiting',
            value: data.requestsWaiting,
            help: 'Trips waiting for an approver’s decision.',
            onClick: () => onShow('pending'),
          },
          {
            key: 's',
            label: 'Settlements waiting',
            value: data.settlementsWaiting,
            help: 'Trips whose settlement, with bills, waits for an approver’s decision.',
            onClick: () => onShow('settling'),
          },
          { key: 'n', label: 'On travel now', value: current.national + current.international, hint: split(current) },
          { key: 'c', label: 'Coming up', value: scheduled.national + scheduled.international, hint: split(scheduled) },
        ]}
      />
      {current.trips.length || scheduled.trips.length ? (
        <Group align="flex-start" gap="lg" wrap="wrap">
          {list('On travel now', current, 'Nobody is travelling', true)}
          {list('Coming up', scheduled, 'No trips are scheduled', false)}
        </Group>
      ) : null}
    </Stack>
  );
}
