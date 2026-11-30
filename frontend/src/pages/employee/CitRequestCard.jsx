import { Button, Group, NumberInput, Paper, Select, Stack, Text, Textarea } from '@mantine/core';
import { useState } from 'react';
import { compliance } from '../../api/compliance';
import { StatusBadge } from '../../components/StatusBadge';
import { BS_MONTH_NAMES_EN } from '../../lib/bs-calendar';
import { fmtMoney, safeAdToBs, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

/** Rigo's CIT Request: ask for a new monthly CIT from this month or a later one; approval changes your CIT plan. */
export function CitRequestCard() {
  const q = useQuery(() => compliance.myCitRequests(), []);
  const bs = safeAdToBs(todayNpt());
  const months = [];
  for (let m = bs?.month ?? 4, i = 0; i < 12; i++) {
    months.push({ value: String(m), label: BS_MONTH_NAMES_EN[m - 1] });
    if (m === 3) break;
    m = m === 12 ? 1 : m + 1;
  }
  const [f, setF] = useState({ amount: '', fromBsMonth: String(bs?.month ?? 4), externalAnnual: '', reason: '' });
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const rows = q.data?.requests ?? [];
  const waiting = rows.find((r) => r.status === 'pending');
  const send = async () => {
    setBusy(true);
    try {
      await compliance.requestCit({
        amount: Number(f.amount),
        fromBsMonth: Number(f.fromBsMonth),
        ...(f.externalAnnual === '' ? {} : { externalAnnual: Number(f.externalAnnual) }),
        reason: f.reason.trim(),
      });
      toast.ok('CIT request sent for approval.');
      setF((x) => ({ ...x, amount: '', externalAnnual: '', reason: '' }));
      q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Paper withBorder radius="md" p="md">
      <Stack gap="sm">
        <Text fw={600}>Change my CIT</Text>
        <Text size="sm" c="dimmed">
          Ask for a new monthly Citizen Investment Trust contribution from a month of this year. Earlier months stay as they are.
        </Text>
        {waiting ? (
          <Group justify="space-between">
            <Text size="sm">
              NPR {fmtMoney(waiting.amount, { decimals: 0 })} a month from {waiting.fromMonth} is waiting for approval.
            </Text>
            <Button
              size="compact-sm"
              variant="subtle"
              color="red"
              onClick={() =>
                compliance
                  .cancelCitRequest(waiting.id)
                  .then(q.reload)
                  .catch((e) => toast.err(e))
              }
            >
              Cancel
            </Button>
          </Group>
        ) : (
          <>
            <Group grow align="flex-start">
              <NumberInput label="Monthly CIT (NPR)" required min={0} thousandSeparator="," value={f.amount} onChange={set('amount')} />
              <Select label="From" data={months} value={f.fromBsMonth} onChange={(v) => v && set('fromBsMonth')(v)} allowDeselect={false} />
              <NumberInput
                label="External CIT (a year)"
                description="Paid outside payroll"
                min={0}
                thousandSeparator=","
                value={f.externalAnnual}
                onChange={set('externalAnnual')}
              />
            </Group>
            <Textarea
              label="Reason"
              required
              autosize
              minRows={1}
              maxLength={1000}
              value={f.reason}
              onChange={(e) => set('reason')(e.currentTarget.value)}
            />
            <Group justify="flex-end">
              <Button loading={busy} disabled={f.amount === '' || !f.reason.trim()} onClick={send}>
                Send for approval
              </Button>
            </Group>
          </>
        )}
        {rows.filter((r) => r.status !== 'pending').length ? (
          <Stack gap={4}>
            {rows
              .filter((r) => r.status !== 'pending')
              .slice(0, 5)
              .map((r) => (
                <Group key={r.id} gap="xs">
                  <StatusBadge status={r.status} />
                  <Text size="sm">
                    NPR {fmtMoney(r.amount, { decimals: 0 })} a month from {r.fromMonth}
                  </Text>
                </Group>
              ))}
          </Stack>
        ) : null}
      </Stack>
    </Paper>
  );
}
