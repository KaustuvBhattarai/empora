import { Button, Group, Modal, SegmentedControl, Select, Stack, Table, Text, Textarea } from '@mantine/core';
import { IconDownload } from '@tabler/icons-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { payroll as payApi, settings as settingsApi } from '../../api';
import { pay } from '../../api/pay';
import { ApprovalChainPreview } from '../../components/ApprovalChainPreview';
import { BsMonthPicker } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { fmtAd, fmtMoney, safeAdToBs, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const STATES = [
  { value: 'requested', label: 'Requested' },
  { value: 'pending', label: 'Waiting' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'mass', label: 'Mass increments' },
];
const TONE = { approved: ['ok', 'Approved'], pending: ['warn', 'Waiting'], rejected: ['bad', 'Rejected'] };
const money = (v) => (v == null ? '—' : fmtMoney(v));
const thisMonth = () => {
  const bs = safeAdToBs(todayNpt());
  return bs ? `${bs.year}-${String(bs.month).padStart(2, '0')}` : '';
};

function ChangeSheet({ id, onClose, onCancelled }) {
  const q = useQuery(() => (id ? pay.payChange(id) : Promise.resolve(null)), [id]);
  const [cancelling, setCancelling] = useState(false);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const d = q.data;
  const c = d?.change;
  const cancel = async () => {
    setBusy(true);
    try {
      const r = await pay.cancelPayChange(id, reason.trim());
      toast.ok(r.pending ? 'Cancellation sent for approval.' : 'Pay change cancelled.');
      setCancelling(false);
      onCancelled();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!id} onClose={onClose} title={c ? `${c.name} (${c.empCode})` : 'Pay change'} centered size="lg">
      {c ? (
        <Stack>
          <Text size="sm" c="dimmed">
            Effective {fmtAd(c.effective)} · posts in {c.postingMonth.label}
            {c.arrearsMonths ? ` · ${c.arrearsMonths} ${c.arrearsMonths === 1 ? 'month' : 'months'} of arrears` : ''}
            {c.reason ? ` · ${c.reason}` : ''}
          </Text>
          <Table>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Head</Table.Th>
                <Table.Th ta="right">Before</Table.Th>
                <Table.Th ta="right">After</Table.Th>
                <Table.Th ta="right">Difference</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {d.heads.map((h) => (
                <Table.Tr key={h.id}>
                  <Table.Td>{h.head}</Table.Td>
                  <Table.Td ta="right">{money(h.before)}</Table.Td>
                  <Table.Td ta="right">{money(h.after)}</Table.Td>
                  <Table.Td ta="right">{money(h.difference)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
          {c.note ? <Text size="sm">{c.note}</Text> : null}
          {c.state === 'pending' ? (
            <>
              <Text size="sm">Waiting on {c.waitingOn?.length ? c.waitingOn.join(', ') : 'an approver'}.</Text>
              <ApprovalChainPreview objectType="profile_change" employeeId={c.employeeId} />
            </>
          ) : null}
          {c.state === 'approved' && cancelling ? (
            <Stack gap="xs">
              <Textarea
                label="Reason for cancelling"
                value={reason}
                onChange={(e) => setReason(e.currentTarget.value)}
                autosize
                minRows={2}
              />
              <Group justify="flex-end">
                <Button variant="default" onClick={() => setCancelling(false)}>
                  Keep
                </Button>
                <Button color="red" disabled={reason.trim().length < 3} loading={busy} onClick={() => void cancel()}>
                  Cancel pay change
                </Button>
              </Group>
            </Stack>
          ) : null}
          {c.state === 'approved' && !cancelling ? (
            <Group justify="space-between">
              <Button component={Link} to={`/employees/${c.employeeId}?tab=pay`} variant="default">
                Open employee pay
              </Button>
              <Button variant="light" color="red" onClick={() => setCancelling(true)}>
                Cancel pay change
              </Button>
            </Group>
          ) : null}
        </Stack>
      ) : (
        <Text size="sm" c="dimmed">
          Loading…
        </Text>
      )}
    </Modal>
  );
}

/**
 * Rigo's Pay Changes: every change of pay, one row per changed head, by state (requested, waiting, approved, rejected,
 * mass increments in progress), with the period, branch, department, head and source filters. A row opens the change;
 * an approved change whose month is not locked can be cancelled.
 */
export default function PayChangesPage() {
  const [f, setF] = useUrlFilters({ state: 'approved', period: '', branch: '', department: '', code: '', source: '' });
  const [open, setOpen] = useState(null);
  const branches = useQuery(() => settingsApi.branches().catch(() => null), []);
  const units = useQuery(() => settingsApi.orgUnits().catch(() => null), []);
  const comps = useQuery(() => payApi.components(), []);
  const query = Object.fromEntries(Object.entries(f).filter(([, v]) => v));
  const q = useQuery(() => pay.payChanges(query), [f.state, f.period, f.branch, f.department, f.code, f.source]);
  const m = /^(\d{4})-(\d{2})$/.exec(f.period);
  const period = m ? { year: Number(m[1]), month: Number(m[2]) } : null;
  const rows = q.data?.rows ?? [];
  return (
    <Stack gap="lg">
      <PageHeader
        title="Pay changes"
        subtitle="Every change of pay, one row per head, with its posting month and the arrears it causes."
        actions={
          <Group gap="xs">
            <Button
              variant="default"
              leftSection={<IconDownload size={16} stroke={1.6} />}
              onClick={() => pay.payChangesCsv(query).catch((e) => toast.err(e))}
            >
              Download CSV
            </Button>
            <Button component={Link} to="/payroll/pay-changes/mass/new">
              New mass increment
            </Button>
          </Group>
        }
      />
      <SegmentedControl value={f.state} onChange={(v) => setF({ state: v })} data={STATES} />
      <Group gap="sm" align="flex-end" wrap="wrap">
        {period ? (
          <>
            <BsMonthPicker
              label="Posting month"
              value={period}
              onChange={(v) => setF({ period: `${v.year}-${String(v.month).padStart(2, '0')}` })}
            />
            <Button variant="subtle" onClick={() => setF({ period: '' })}>
              All months
            </Button>
          </>
        ) : (
          <Button variant="default" onClick={() => setF({ period: thisMonth() })}>
            Pick a posting month
          </Button>
        )}
        <Select
          label="Branch"
          placeholder="All branches"
          clearable
          data={(branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
          value={f.branch || null}
          onChange={(v) => setF({ branch: v ?? '' })}
          w={180}
        />
        <Select
          label="Department"
          placeholder="All departments"
          clearable
          data={(units.data?.orgUnits ?? []).filter((u) => u.kind === 'department').map((u) => ({ value: u.id, label: u.name_en }))}
          value={f.department || null}
          onChange={(v) => setF({ department: v ?? '' })}
          w={180}
        />
        <Select
          label="Head"
          placeholder="All heads"
          clearable
          searchable
          data={(comps.data?.components ?? []).map((c) => ({ value: c.code, label: c.name_en }))}
          value={f.code || null}
          onChange={(v) => setF({ code: v ?? '' })}
          w={200}
        />
        <Select
          label="Source"
          placeholder="All"
          clearable
          data={[
            { value: 'structure', label: 'Salary structure' },
            { value: 'individual', label: 'Individual Assignment' },
          ]}
          value={f.source || null}
          onChange={(v) => setF({ source: v ?? '' })}
          w={190}
        />
      </Group>
      {f.state === 'mass' ? (
        <DataTable
          rows={q.data?.batches ?? []}
          rowKey={(b) => b.id}
          loading={q.loading}
          error={q.error}
          emptyTitle="No mass increments in progress"
          rowHref={(b) => (b.kind === 'increment' ? `/payroll/pay-changes/mass/${b.id}` : '/approvals?kind=pay_change_batch')}
          columns={[
            { key: 'head', header: 'Head', render: (b) => b.head },
            { key: 'effective', header: 'Effective', render: (b) => (b.effective ? fmtAd(b.effective) : '—') },
            { key: 'rows', header: 'Employees', align: 'right', render: (b) => b.rows },
            { key: 'by', header: 'By', render: (b) => b.by ?? '—' },
            {
              key: 'status',
              header: 'State',
              render: (b) => <StatusPill tone={b.status === 'draft' ? 'neutral' : 'warn'}>{b.statusLabel}</StatusPill>,
            },
          ]}
        />
      ) : (
        <DataTable
          rows={rows}
          rowKey={(r) => r.id}
          loading={q.loading}
          error={q.error}
          pageSize={50}
          caption="Pay changes"
          emptyTitle="No pay changes"
          emptyHint="Nothing matches these filters."
          onRowClick={(r) => setOpen(r.id)}
          columns={[
            {
              key: 'emp',
              header: 'Employee',
              sortValue: (r) => r.name,
              render: (r) => (
                <div>
                  <Text size="sm" fw={500}>
                    {r.name}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {r.empCode}
                  </Text>
                </div>
              ),
            },
            { key: 'effective', header: 'Effective (BS)', sortValue: (r) => r.effective, render: (r) => fmtAd(r.effective) },
            { key: 'head', header: 'Head', sortValue: (r) => r.head, render: (r) => r.head },
            { key: 'before', header: 'Before', align: 'right', render: (r) => money(r.before) },
            { key: 'after', header: 'After', align: 'right', render: (r) => money(r.after) },
            { key: 'diff', header: 'Difference', align: 'right', render: (r) => money(r.difference) },
            { key: 'reason', header: 'Reason', render: (r) => r.reason ?? '—' },
            { key: 'posting', header: 'Posting month', render: (r) => r.postingMonth.label },
            { key: 'arrears', header: 'Arrears months', align: 'right', render: (r) => r.arrearsMonths || '—' },
            {
              key: 'state',
              header: 'State',
              render: (r) => {
                const [tone, word] = TONE[r.state] ?? ['neutral', r.state];
                return <StatusPill tone={tone}>{word}</StatusPill>;
              },
            },
          ]}
        />
      )}
      <ChangeSheet id={open} onClose={() => setOpen(null)} onCancelled={() => q.reload()} />
    </Stack>
  );
}
