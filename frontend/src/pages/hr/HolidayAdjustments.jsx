import { Badge, Button, Group, Modal, Paper, Select, Stack, Text, Textarea, TextInput } from '@mantine/core';
import { useState } from 'react';
import { payroll as payrollApi, shifts as shiftApi } from '../../api';
import { useAuth } from '../../auth/AuthProvider';
import { ErrorState } from '../../components/feedback';
import { AREA } from '../../lib/access';
import { dualDate } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

/** Run statuses that still take one-time inputs (payroll's INPUT_STATUSES). */
const OPEN_RUNS = ['draft', 'preflight_failed', 'computed', 'reviewed'];
const KIND = { locked_day: 'Locked day', ot_slip: 'Approved overtime' };

function change(a) {
  if (a.kind === 'ot_slip') return `Overtime approved as ${a.before.otDayType}, now ${a.after.otDayType}`;
  const lop = (v) => (v.lopDays == null ? '' : `, loss of pay ${v.lopDays} ${v.lopDays === '1' ? 'day' : 'days'}`);
  return `${a.before.status}${lop(a.before)} → ${a.after.status}${lop(a.after)}`;
}

/**
 * Holiday changes that would alter what payroll has locked (a locked attendance day, or overtime already approved or
 * paid). Nothing locked was rewritten: payroll settles each item in a run that is still open, as an ARREARS one-time
 * input, or dismisses it with a reason. Shown only while items are open; `version` reloads it with the holiday list.
 */
export function HolidayAdjustmentsPanel({ version }) {
  const { hasRole } = useAuth();
  const canSettle = hasRole(...AREA.payroll);
  const q = useQuery(() => shiftApi.holidayAdjustments(), [version]);
  const [settling, setSettling] = useState(null);
  const [dismissing, setDismissing] = useState(null);
  if (q.error) return <ErrorState error={q.error} title="Could not load holiday adjustments" onRetry={q.reload} compact />;
  const items = q.data?.adjustments ?? [];
  if (!items.length) return null;
  return (
    <Paper withBorder p="md" style={{ borderColor: 'var(--mantine-color-orange-5)' }}>
      <Stack gap={8}>
        <Group gap={6} wrap="nowrap" align="flex-start">
          <Badge variant="light" color="orange" size="sm">
            Payroll
          </Badge>
          <Text size="sm" fw={600}>
            {q.data.total} holiday {q.data.total === 1 ? 'change reaches' : 'changes reach'} records payroll has locked
          </Text>
        </Group>
        <Text size="xs" c="dimmed">
          Nothing locked was changed. {canSettle ? 'Settle each item' : 'Payroll settles each item'} through a payroll run that is still
          open (an arrears line pays or recovers the difference), or dismisses it with a reason.
        </Text>
        {items.map((a) => (
          <Group key={a.id} justify="space-between" wrap="nowrap" align="flex-start" gap="sm">
            <Stack gap={0} style={{ minWidth: 0 }}>
              <Text size="sm">
                {a.nameEn} ({a.empCode}), {dualDate(a.local_date)}: {change(a)}
              </Text>
              <Text size="xs" c="dimmed">
                {KIND[a.kind]}. {a.reason} {a.effect}
                {a.lockedPayslip
                  ? ` Paid in the locked ${a.lockedPayslip.runType.replace('_', ' ')} run of BS ${a.lockedPayslip.bsYear}-${a.lockedPayslip.bsMonth}.`
                  : ''}
              </Text>
            </Stack>
            {canSettle ? (
              <Group gap={4} wrap="nowrap">
                <Button size="compact-xs" variant="light" onClick={() => setSettling(a)}>
                  Settle
                </Button>
                <Button size="compact-xs" variant="subtle" color="gray" onClick={() => setDismissing(a)}>
                  Dismiss
                </Button>
              </Group>
            ) : null}
          </Group>
        ))}
        {q.data.total > items.length ? (
          <Text size="xs" c="dimmed">
            and {q.data.total - items.length} more.
          </Text>
        ) : null}
      </Stack>
      <SettleModal item={settling} onClose={() => setSettling(null)} onDone={q.reload} />
      <DismissModal item={dismissing} onClose={() => setDismissing(null)} onDone={q.reload} />
    </Paper>
  );
}

function SettleModal({ item, onClose, onDone }) {
  const runs = useQuery(() => (item ? payrollApi.runs() : Promise.resolve(null)), [item?.id]);
  const [runId, setRunId] = useState(null);
  const [amount, setAmount] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const open = (runs.data?.runs ?? []).filter((r) => OPEN_RUNS.includes(r.status) && r.run_type !== 'bonus');
  const valid = runId && /^-?\d+(\.\d{1,2})?$/.test(amount.trim()) && Number(amount) !== 0;
  const close = () => {
    setRunId(null);
    setAmount('');
    setNote('');
    onClose();
  };
  const save = async () => {
    setBusy(true);
    try {
      await shiftApi.settleHolidayAdjustment(item.id, { runId, amount: amount.trim(), ...(note.trim() ? { note: note.trim() } : {}) });
      toast.ok('Added to the payroll run as arrears');
      close();
      onDone();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!item} onClose={close} title="Settle through a payroll run" centered>
      {item ? (
        <Stack>
          <Text size="sm" c="dimmed">
            {item.nameEn}, {dualDate(item.local_date)}: {change(item)}. Enter the difference to pay (or, negative, to recover); it is added
            to the run as an ARREARS one-time input. The locked payslip stays as it is.
          </Text>
          {runs.error ? <ErrorState error={runs.error} onRetry={runs.reload} compact /> : null}
          <Select
            label="Payroll run"
            placeholder={open.length ? 'Choose an open run' : 'No open run: create one in Payroll first'}
            data={open.map((r) => ({ value: r.id, label: `BS ${r.bs_year}-${r.bs_month} ${r.run_type.replace('_', ' ')} (${r.status})` }))}
            value={runId}
            onChange={setRunId}
            disabled={!open.length}
          />
          <TextInput
            label="Amount (Rs)"
            placeholder="e.g. 967.74 or -450"
            value={amount}
            onChange={(e) => setAmount(e.currentTarget.value)}
          />
          <Textarea
            label="Note (optional)"
            maxLength={200}
            autosize
            minRows={2}
            value={note}
            onChange={(e) => setNote(e.currentTarget.value)}
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={close}>
              Cancel
            </Button>
            <Button onClick={save} loading={busy} disabled={!valid}>
              Add arrears
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}

function DismissModal({ item, onClose, onDone }) {
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const close = () => {
    setReason('');
    onClose();
  };
  const save = async () => {
    setBusy(true);
    try {
      await shiftApi.dismissHolidayAdjustment(item.id, reason.trim());
      toast.ok('Dismissed');
      close();
      onDone();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!item} onClose={close} title="Dismiss without a pay change" centered>
      {item ? (
        <Stack>
          <Text size="sm" c="dimmed">
            {item.nameEn}, {dualDate(item.local_date)}: {change(item)}. Say why no pay correction is needed; the reason is kept with the
            item and in the audit log.
          </Text>
          <Textarea
            label="Reason"
            required
            minLength={5}
            maxLength={300}
            autosize
            minRows={2}
            value={reason}
            onChange={(e) => setReason(e.currentTarget.value)}
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={close}>
              Cancel
            </Button>
            <Button color="gray" onClick={save} loading={busy} disabled={reason.trim().length < 5}>
              Dismiss
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}
