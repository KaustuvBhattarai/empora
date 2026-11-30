import { Button, Group, NumberInput, Paper, Stack, Text, TextInput } from '@mantine/core';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { bsMonthLabel, fmtMoney } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { BsMonthPicker } from '../BsDatePicker';
import { StatusBadge } from '../StatusBadge';

/**
 * The employee's additional SSF (PP-3): this month's voluntary amount on top of the 11%, and a request to start,
 * change or stop it from a month. HR approves it in Approvals; it then shows on payslips from that month.
 */
export function AdditionalSsfCard() {
  const q = useQuery(() => payApi.mySsfRequests(), []);
  const [asking, setAsking] = useState(false);
  const [amount, setAmount] = useState('');
  const [ym, setYm] = useState(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  if (q.error || !q.data) return null;
  const cur = q.data.current;
  const pending = (q.data.requests ?? []).find((r) => r.status === 'pending');
  const start = () => {
    setAmount(Number(cur.amount) > 0 ? Number(cur.amount) : '');
    setYm({ year: cur.bsYear, month: cur.bsMonth });
    setNote('');
    setAsking(true);
  };
  const send = async () => {
    setBusy(true);
    try {
      await payApi.requestSsfAdditional({
        amount: String(amount || 0),
        fromBsYear: ym.year,
        fromBsMonth: ym.month,
        note: note.trim() || null,
      });
      toast.ok('Request sent to HR.');
      setAsking(false);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Paper withBorder p="md">
      <Stack gap="sm">
        <Group justify="space-between" wrap="wrap">
          <Stack gap={2}>
            <Text fw={600}>Additional SSF</Text>
            <Text size="sm" c="dimmed">
              {Number(cur.amount) > 0
                ? `${fmtMoney(cur.amount)} a month on top of the 11% of Basic. It counts as a retirement contribution for tax.`
                : 'Pay more into SSF than the 11% of Basic. It counts as a retirement contribution for tax.'}
            </Text>
          </Stack>
          {!asking ? (
            <Button variant="default" onClick={start}>
              {`Request a change from ${bsMonthLabel(cur.bsYear, cur.bsMonth)}`}
            </Button>
          ) : null}
        </Group>
        {pending ? (
          <Group gap="xs">
            <StatusBadge status="pending" />
            <Text size="sm">
              {Number(pending.amount) > 0 ? `${fmtMoney(pending.amount)} a month from ${pending.from}` : `Stop from ${pending.from}`}
            </Text>
          </Group>
        ) : null}
        {asking ? (
          <Stack gap="sm">
            <NumberInput
              label="Amount a month (NPR)"
              min={0}
              thousandSeparator=","
              value={amount}
              onChange={setAmount}
              description="0 stops it."
            />
            <BsMonthPicker label="From" value={ym} onChange={setYm} />
            <TextInput label="Note" value={note} onChange={(e) => setNote(e.currentTarget.value)} maxLength={500} />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setAsking(false)} disabled={busy}>
                Cancel
              </Button>
              <Button onClick={send} loading={busy}>
                Send request
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Stack>
    </Paper>
  );
}
