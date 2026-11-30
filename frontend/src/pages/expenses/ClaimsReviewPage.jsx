import { Anchor, Button, Group, SegmentedControl, Select, Stack, Text } from '@mantine/core';
import { IconDownload, IconPlus, IconReceiptRefund } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { get } from '../../api/client';
import { expenses as api } from '../../api/expenses';
import { useAuth } from '../../auth/AuthProvider';
import { DateField } from '../../components/BsDatePicker';
import { EmployeePicker } from '../../components/EmployeePicker';
import { Drawer } from '../../components/Panel';
import { DataTable } from '../../components/DataTable';
import { EmptyState } from '../../components/EmptyState';
import { StatStrip } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { bsMonthLabel } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { ClaimBadge, ClaimDrawer, ClaimForm, money, payoutLabel, span } from './shared';

/** Rigo's Assign Expense Claim: HR files a claim for an employee; it follows the employee's approval chain. */
function AssignClaim({ opened, onClose, onDone }) {
  const [employeeId, setEmployeeId] = useState(null);
  const policy = useQuery(() => (opened ? api.policy() : Promise.resolve(null)), [opened]);
  const close = () => {
    setEmployeeId(null);
    onClose();
  };
  return (
    <Drawer opened={opened} onClose={close} size="lg" title={<Text fw={600}>Assign an expense claim</Text>}>
      <Stack gap="md">
        <EmployeePicker required value={employeeId} onChange={setEmployeeId} />
        {employeeId && policy.data ? (
          <ClaimForm
            key={employeeId}
            policy={policy.data}
            employeeId={employeeId}
            onDone={(id) => {
              setEmployeeId(null);
              onDone(id);
            }}
          />
        ) : null}
      </Stack>
    </Drawer>
  );
}

/** The payroll payments behind each headline number (`payout` in the URL). */
const PAYOUT = {
  pay: { title: 'To pay in a coming pay run', test: (r) => r.kind === 'Pay' },
  recover: { title: 'To recover in a coming pay run', test: (r) => r.kind === 'Recover' },
  all: { title: 'Waiting for a pay run', test: () => true },
};

const SOURCE = { expense_claim: 'Expense claim', travel_advance: 'Travel advance', travel_settlement: 'Travel settlement' };

/** Claims of the team (managers) or the company (HR): review with receipts, approve less with a reason, see what payroll will pay. */
export default function ClaimsReviewPage() {
  const { hasRole } = useAuth();
  const hr = hasRole('hr');
  const canOpen = useCanOpen();
  const [f, setFilters] = useUrlFilters({
    filter: 'pending',
    payout: '',
    open: '',
    from: '',
    to: '',
    branchId: '',
    orgUnitId: '',
    assign: '',
  });
  // ?assign=1 (from Approvals > All requests > Assign) opens the form at once.
  const [assigning, setAssigningState] = useState(hr && f.assign === '1');
  const setAssigning = (v) => {
    setAssigningState(v);
    if (!v && f.assign) setFilters({ assign: '' });
  };
  const [lookups, setLookups] = useState({ branches: [], units: [] });
  useEffect(() => {
    if (!hr) return;
    get('/people/structure')
      .then((r) =>
        setLookups({
          branches: r.branches.map((b) => ({ value: b.id, label: b.name_en })),
          units: r.units.map((u) => ({ value: u.id, label: u.name_en })),
        }),
      )
      .catch(() => undefined);
  }, [hr]);
  const narrow = Object.fromEntries(['from', 'to', 'branchId', 'orgUnitId'].filter((k) => f[k]).map((k) => [k, f[k]]));
  const q = useQuery(
    () => api.claims({ scope: hr ? 'all' : 'team', ...(f.filter === 'all' ? {} : { status: f.filter }), ...narrow }),
    [f.filter, JSON.stringify(narrow)],
  );
  const pending = useQuery(() => (hr ? api.pendingPayment() : Promise.resolve(null)), []);
  const setOpen = (id) => setFilters({ open: id ?? '' });
  const rows = q.data?.claims ?? [];
  const payRows = pending.data?.rows ?? [];
  const toPay = payRows.filter(PAYOUT.pay.test).reduce((a, r) => a + Number(r.amount), 0);
  const toRecover = payRows.filter(PAYOUT.recover.test).reduce((a, r) => a + Number(r.amount), 0);
  const payout = hr ? PAYOUT[f.payout] : null;
  const payShown = payout ? payRows.filter(payout.test) : [];
  const togglePayout = (value) => setFilters({ payout: f.payout === value ? '' : value });
  const download = () => api.downloadReport('pending-payment').catch((e) => toast.err(e, 'Download failed'));

  return (
    <Stack gap="lg">
      <PageHeader
        title="Expense claims"
        subtitle={
          hr
            ? 'Every claim in the company. After the manager approves, HR gives the final approval; approved amounts are paid in the next pay run.'
            : 'Claims from your team waiting for you, and what happened to earlier ones.'
        }
        actions={
          <Group gap="xs">
            <SegmentedControl
              size="xs"
              value={f.filter}
              onChange={(v) => setFilters({ filter: v, payout: '' })}
              aria-label="Show claims"
              data={[
                { value: 'pending', label: 'Waiting' },
                { value: 'approved', label: 'Approved' },
                { value: 'rejected', label: 'Rejected' },
                { value: 'paid', label: 'Paid' },
                { value: 'all', label: 'All' },
              ]}
            />
            {hr ? (
              <Button size="xs" variant="default" leftSection={<IconPlus size={14} />} onClick={() => setAssigning(true)}>
                Assign claim
              </Button>
            ) : null}
          </Group>
        }
      />
      <Group gap="sm" align="flex-end" wrap="wrap">
        <DateField label="From" value={f.from || null} onChange={(v) => setFilters({ from: v ?? '' })} w={160} />
        <DateField label="To" value={f.to || null} onChange={(v) => setFilters({ to: v ?? '' })} w={160} />
        {hr ? (
          <>
            <Select
              label="Branch"
              placeholder="All branches"
              data={lookups.branches}
              value={f.branchId || null}
              onChange={(v) => setFilters({ branchId: v ?? '' })}
              clearable
              searchable
              w={180}
            />
            <Select
              label="Department"
              placeholder="All departments"
              data={lookups.units}
              value={f.orgUnitId || null}
              onChange={(v) => setFilters({ orgUnitId: v ?? '' })}
              clearable
              searchable
              w={200}
            />
          </>
        ) : null}
      </Group>
      <AssignClaim
        opened={assigning}
        onClose={() => setAssigning(false)}
        onDone={(id) => {
          setAssigning(false);
          void q.reload();
          setOpen(id);
        }}
      />
      {hr ? (
        <StatStrip
          label="Payments waiting for payroll"
          stats={[
            {
              key: 'p',
              label: 'To pay in the next pay run',
              value: money(toPay),
              hint: 'Approved claims and travel settlements',
              help: 'Approved amounts payroll will pay with a coming salary: expense claims, travel advances and travel settlements.',
              onClick: () => togglePayout('pay'),
              active: f.payout === 'pay',
            },
            {
              key: 'r',
              label: 'To recover',
              value: money(toRecover),
              hint: 'Unspent travel advances',
              help: 'Unspent travel advances that payroll will deduct from a coming salary.',
              onClick: () => togglePayout('recover'),
              active: f.payout === 'recover',
            },
            {
              key: 'n',
              label: 'Items',
              value: payRows.length,
              hint: 'Payments and recoveries',
              help: 'Every payment and recovery that is waiting for a pay run.',
              onClick: () => togglePayout('all'),
              active: f.payout === 'all',
            },
          ]}
        />
      ) : null}
      {payout ? (
        <Stack gap="sm">
          <SectionTitle
            hint="Each row is paid or recovered with the salary of the pay run it falls in."
            actions={
              <Group gap="xs">
                <Button variant="default" size="xs" leftSection={<IconDownload size={14} />} onClick={download}>
                  Download list
                </Button>
                <Button variant="subtle" size="xs" onClick={() => setFilters({ payout: '' })}>
                  Back to claims
                </Button>
              </Group>
            }
          >
            {`${payout.title} (${payShown.length})`}
          </SectionTitle>
          <DataTable
            rows={payShown}
            rowKey={(r) => r.id}
            loading={pending.loading}
            error={pending.error}
            onRetry={() => void pending.reload()}
            emptyTitle="Nothing waiting for payroll"
            emptyHint="Approved claims and travel settlements appear here until the pay run that pays them is locked."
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
                key: 'f',
                header: 'For',
                render: (r) => (
                  <>
                    <Text size="sm" style={{ overflowWrap: 'anywhere' }}>
                      {r.note || SOURCE[r.sourceType] || '—'}
                    </Text>
                    {r.note && SOURCE[r.sourceType] ? (
                      <Text size="xs" c="dimmed">
                        {SOURCE[r.sourceType]}
                      </Text>
                    ) : null}
                  </>
                ),
              },
              {
                key: 'k',
                header: 'Pay or recover',
                render: (r) => (
                  <StatusPill tone={r.kind === 'Recover' ? 'warning' : 'info'}>{r.kind === 'Recover' ? 'Recover' : 'Pay'}</StatusPill>
                ),
              },
              {
                key: 'a',
                header: 'Amount',
                align: 'right',
                nowrap: true,
                render: (r) => <span className="num">{money(r.amount)}</span>,
              },
              {
                key: 'run',
                header: 'Pay run',
                render: (r) => <Text size="sm">{r.bsYear ? bsMonthLabel(r.bsYear, r.bsMonth ?? 1) : 'Next pay run'}</Text>,
              },
              {
                key: 'go',
                header: '',
                align: 'right',
                render: (r) =>
                  r.sourceType === 'expense_claim' ? (
                    <Button variant="subtle" size="compact-sm" onClick={() => setOpen(r.sourceId)}>
                      Open claim
                    </Button>
                  ) : r.sourceType === 'travel_advance' && canOpen('/expenses/travel') ? (
                    <Anchor component={Link} to={`/expenses/travel?filter=all&open=${r.sourceId}`} size="sm">
                      Open trip
                    </Anchor>
                  ) : null,
              },
            ]}
          />
        </Stack>
      ) : !q.loading && !q.error && rows.length === 0 ? (
        <EmptyState
          icon={<IconReceiptRefund size={20} stroke={1.6} />}
          title={f.filter === 'pending' ? 'Nothing waiting for a decision' : 'No claims here'}
          hint={f.filter === 'pending' ? 'New claims from your team will show here and in Approvals.' : 'Try another filter.'}
        />
      ) : (
        <DataTable
          rows={rows}
          rowKey={(c) => c.id}
          loading={q.loading}
          error={q.error}
          onRetry={() => void q.reload()}
          onRowClick={(c) => setOpen(c.id)}
          rowLabel={(c) => `Open claim ${c.title} from ${c.employeeName}`}
          columns={[
            {
              key: 'e',
              header: 'Employee',
              render: (c) => (
                <>
                  <Text size="sm" fw={500}>
                    {c.employeeName}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {c.empCode}
                  </Text>
                </>
              ),
            },
            {
              key: 't',
              header: 'Claim',
              render: (c) => (
                <>
                  <Text size="sm">{c.title}</Text>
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
              render: (c) => <span className="num">{money(c.totalApproved ?? c.totalClaimed)}</span>,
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
      <ClaimDrawer
        id={f.open || null}
        onClose={() => setOpen(null)}
        onChanged={() => {
          void q.reload();
          void pending.reload();
        }}
      />
    </Stack>
  );
}
