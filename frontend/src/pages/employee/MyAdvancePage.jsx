import { Button, Group, NumberInput, Paper, Select, Stack, Text, Textarea } from '@mantine/core';
import { useState } from 'react';
import { pay } from '../../api/pay';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { EmptyState } from '../../components/EmptyState';
import { StatStrip } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { fmtAd, fmtMoney } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const TONE = { pending: 'warning', approved: 'success', rejected: 'danger', cancelled: 'neutral' };

/** Employee: Rigo's Advance request, within the company's salary advance rule (PS-19). */
export default function MyAdvancePage() {
  const q = useQuery(() => pay.myAdvances(), []);
  const [cancel, setCancel] = useState(null);
  const e = q.data?.eligibility;
  return (
    <Stack gap="lg">
      <PageHeader
        title="Salary advance"
        subtitle="Request an advance on your salary. It is repaid from your pay over the months you choose."
      />
      {e && !e.available ? (
        <EmptyState title="Salary advances are not available" hint={e.reason} />
      ) : e ? (
        <>
          <StatStrip
            stats={[
              { key: 'max', label: 'Most you can request', value: fmtMoney(e.maxAmount) },
              { key: 'base', label: 'Eligible salary', value: fmtMoney(e.eligibleSalary), hint: `${Number(e.maxPercent)}% of it` },
              { key: 'months', label: 'Repaid over', value: `Up to ${e.maxInstallments} months` },
            ]}
          />
          <RequestForm e={e} onSaved={() => void q.reload()} />
        </>
      ) : null}
      <SectionTitle>Your requests</SectionTitle>
      <DataTable
        rows={q.data?.requests ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        emptyTitle="No advance requests"
        columns={[
          { key: 'on', header: 'Requested on', render: (r) => fmtAd(r.createdAt.slice(0, 10)) },
          {
            key: 'amount',
            header: 'Amount',
            align: 'right',
            render: (r) => <span className="num">{fmtMoney(r.amount)}</span>,
          },
          { key: 'months', header: 'Repaid over', render: (r) => `${r.installments} months from ${r.start}` },
          {
            key: 'reason',
            header: 'Reason',
            render: (r) => (
              <Text size="sm" lineClamp={2}>
                {r.reason}
              </Text>
            ),
          },
          {
            key: 'status',
            header: 'Status',
            render: (r) => (
              <>
                <StatusPill tone={TONE[r.status]}>{r.statusLabel}</StatusPill>
                {r.decisionReason ? (
                  <Text size="xs" c="dimmed">
                    {r.decisionReason}
                  </Text>
                ) : null}
              </>
            ),
          },
          {
            key: 'act',
            header: '',
            align: 'right',
            render: (r) =>
              r.status === 'pending' ? (
                <Button size="xs" variant="subtle" color="gray" onClick={() => setCancel(r)}>
                  Withdraw
                </Button>
              ) : null,
          },
        ]}
      />
      <ConfirmDialog
        opened={!!cancel}
        onClose={() => setCancel(null)}
        title="Withdraw this request?"
        confirmLabel="Withdraw"
        message={cancel ? `Your request for ${fmtMoney(cancel.amount)} will be withdrawn.` : ''}
        onConfirm={async () => {
          try {
            await pay.cancelAdvance(cancel.id);
            toast.ok('Request withdrawn.');
            await q.reload();
          } catch (err) {
            toast.err(err);
          }
        }}
      />
    </Stack>
  );
}

function RequestForm({ e, onSaved }) {
  const months = e.startMonths.map((m) => ({ value: `${m.bsYear}-${m.bsMonth}`, label: m.label }));
  const [amount, setAmount] = useState('');
  const [installments, setInstallments] = useState(String(e.maxInstallments));
  const [start, setStart] = useState(months[0]?.value ?? null);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const over = amount !== '' && Number(amount) > Number(e.maxAmount);
  const submit = async () => {
    const [y, m] = start.split('-').map(Number);
    setBusy(true);
    try {
      await pay.requestAdvance({
        amount: Number(amount).toFixed(2),
        installments: Number(installments),
        startBsYear: y,
        startBsMonth: m,
        reason: reason.trim(),
      });
      toast.ok('Request sent for approval.');
      setAmount('');
      setReason('');
      onSaved();
    } catch (err) {
      toast.err(err);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Paper withBorder p="lg" radius="md">
      <Stack>
        <SectionTitle order={3}>Request an advance</SectionTitle>
        <Group grow align="flex-start">
          <NumberInput
            label="Amount"
            value={amount}
            onChange={(v) => setAmount(v === '' ? '' : String(v))}
            min={1}
            max={Number(e.maxAmount)}
            decimalScale={2}
            thousandSeparator=","
            error={over ? `The most you can request is ${fmtMoney(e.maxAmount)}` : null}
            required
          />
          <Select
            label="Repaid over"
            value={installments}
            onChange={(v) => setInstallments(v)}
            data={Array.from({ length: e.maxInstallments }, (_, i) => ({ value: String(i + 1), label: `${i + 1} month${i ? 's' : ''}` }))}
            allowDeselect={false}
          />
          <Select label="Starting from" value={start} onChange={setStart} data={months} allowDeselect={false} />
        </Group>
        <Textarea label="Reason" value={reason} onChange={(ev) => setReason(ev.currentTarget.value)} autosize minRows={2} required />
        <Group justify="flex-end">
          <Button
            loading={busy}
            disabled={!amount || Number(amount) <= 0 || over || reason.trim().length < 3 || !start}
            onClick={() => void submit()}
          >
            Send request
          </Button>
        </Group>
      </Stack>
    </Paper>
  );
}
