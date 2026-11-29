import { Button, Group, Stack, Text } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconPlus, IconReceiptRefund } from '@tabler/icons-react';
import { useState } from 'react';
import { expenses as api } from '../../api/expenses';
import { DataTable } from '../../components/DataTable';
import { EmptyState } from '../../components/EmptyState';
import { StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { ClaimBadge, ClaimDrawer, ClaimForm, money, payoutLabel, span } from './shared';

/** What each headline number shows when clicked (`filter` in the URL): the claims with that status. */
const SHOWING = { pending: 'waiting for approval', approved: 'approved and not paid yet', paid: 'paid' };

/** Employee expense claims: file one with receipts, follow it through approval and into the salary. */
export default function MyClaimsPage() {
  const policy = useQuery(() => api.policy(), []);
  const q = useQuery(() => api.claims({ scope: 'own' }), []);
  const [{ filter }, setFilters] = useUrlFilters({ filter: '' });
  const [form, setForm] = useState(null);
  const [open, setOpen] = useState(null);
  const rows = q.data?.claims ?? [];
  const sum = (f, v) => rows.filter(f).reduce((a, c) => a + Number(v(c) ?? 0), 0);
  const waiting = rows.filter((c) => c.status === 'pending');
  const toBePaid = sum(
    (c) => c.status === 'approved',
    (c) => c.totalApproved,
  );
  const paid = sum(
    (c) => c.status === 'paid',
    (c) => c.totalApproved,
  );
  const shown = SHOWING[filter] ? rows.filter((c) => c.status === filter) : rows;
  const toggle = (value) => setFilters({ filter: filter === value ? '' : value });
  const newClaim = () => setForm({ claim: null });

  return (
    <Stack gap="lg">
      <PageHeader
        title="Expense claims"
        subtitle="Claim money you spent for work. Approved claims are paid with your next salary and are not taxed."
        actions={
          <Button leftSection={<IconPlus size={16} />} onClick={newClaim} disabled={!policy.data}>
            New claim
          </Button>
        }
      />
      <StatStrip
        label="Your claims"
        stats={[
          {
            key: 'w',
            label: 'Waiting for approval',
            value: waiting.length,
            hint: waiting.length
              ? money(
                  sum(
                    (c) => c.status === 'pending',
                    (c) => c.totalClaimed,
                  ),
                )
              : undefined,
            help: 'Claims you have sent that your manager or HR has not decided yet, and the amount you claimed.',
            onClick: () => toggle('pending'),
            active: filter === 'pending',
          },
          {
            key: 'a',
            label: 'Approved, to be paid',
            value: money(toBePaid),
            help: 'The approved amount of your claims that are approved but not paid yet. They are paid with your next salary.',
            onClick: () => toggle('approved'),
            active: filter === 'approved',
          },
          {
            key: 'p',
            label: 'Paid so far',
            value: money(paid),
            help: 'The approved amount of all your claims that have been paid, with a salary or outside payroll.',
            onClick: () => toggle('paid'),
            active: filter === 'paid',
          },
        ]}
      />
      {SHOWING[filter] && rows.length ? (
        <Group gap="xs" wrap="wrap">
          <Text size="sm" c="dimmed">
            Showing {shown.length} {shown.length === 1 ? 'claim' : 'claims'} {SHOWING[filter]}.
          </Text>
          <Button variant="subtle" size="compact-sm" onClick={() => setFilters({ filter: '' })}>
            Show all claims
          </Button>
        </Group>
      ) : null}
      {!q.loading && !q.error && rows.length === 0 ? (
        <EmptyState
          icon={<IconReceiptRefund size={20} stroke={1.6} />}
          title="No claims yet"
          hint="Spent your own money on taxis, fuel, meals or supplies for work? Claim it back with the receipt."
          {...(policy.data ? { action: { label: 'New claim', onClick: newClaim } } : {})}
        />
      ) : (
        <DataTable
          rows={shown}
          rowKey={(c) => c.id}
          loading={q.loading}
          error={q.error}
          onRetry={() => void q.reload()}
          onRowClick={(c) => setOpen(c.id)}
          rowLabel={(c) => `Open claim ${c.title}`}
          emptyTitle={`No claims ${SHOWING[filter] ?? 'here'}`}
          emptyAction={{ label: 'Show all claims', onClick: () => setFilters({ filter: '' }), variant: 'default' }}
          columns={[
            {
              key: 't',
              header: 'Claim',
              render: (c) => (
                <>
                  <Text size="sm" fw={500}>
                    {c.title}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {c.firstDate && c.lastDate ? span(c.firstDate, c.lastDate) : ''} · {c.items} {c.items === 1 ? 'item' : 'items'}
                  </Text>
                </>
              ),
            },
            {
              key: 'a',
              header: 'Amount',
              align: 'right',
              nowrap: true,
              render: (c) => (
                <>
                  <Text size="sm" className="num">
                    {money(c.totalApproved ?? c.totalClaimed)}
                  </Text>
                  {c.totalApproved && c.totalApproved !== c.totalClaimed ? (
                    <Text size="xs" c="dimmed" className="num">
                      of {money(c.totalClaimed)}
                    </Text>
                  ) : null}
                </>
              ),
            },
            { key: 's', header: 'Status', render: (c) => <ClaimBadge status={c.status} /> },
            {
              key: 'p',
              header: 'Payment',
              render: (c) => (
                <Text size="sm" c="dimmed">
                  {c.payoutStatus
                    ? payoutLabel({ status: c.payoutStatus, bsYear: c.payBsYear, bsMonth: c.payBsMonth, code: 'EXP_REIMB' })
                    : c.paymentMethod === 'cash'
                      ? 'Paid outside payroll'
                      : '—'}
                </Text>
              ),
            },
          ]}
        />
      )}
      <Drawer
        opened={!!form}
        onClose={() => setForm(null)}
        size="lg"
        title={<Text fw={600}>{form?.claim ? 'Edit claim' : 'New expense claim'}</Text>}
      >
        {form && policy.data ? (
          <ClaimForm
            policy={policy.data}
            claim={form.claim}
            onDone={(id) => {
              setForm(null);
              void q.reload();
              setOpen(id);
            }}
          />
        ) : null}
      </Drawer>
      <ClaimDrawer
        id={open}
        onClose={() => setOpen(null)}
        onChanged={() => void q.reload()}
        onEdit={(d) => {
          setOpen(null);
          setForm({ claim: d });
        }}
      />
    </Stack>
  );
}
