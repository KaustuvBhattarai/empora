import {
  Anchor,
  Badge,
  Button,
  Collapse,
  Group,
  Modal,
  NumberInput,
  Paper,
  Select,
  Stack,
  Table,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { useState } from 'react';
import { shifts as shiftApi } from '../../api';
import { ErrorState } from '../../components/feedback';
import { dualDate } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const STATUS = {
  official: { color: 'teal', label: 'Official' },
  secondary: { color: 'gray', label: 'Secondary source' },
  projected: { color: 'orange', label: 'Projected' },
};
const CORRECTION_STATUS = { pending: 'Waiting for approval', applied: 'Applied', rejected: 'Rejected', cancelled: 'Withdrawn' };

function StatusBadge({ status }) {
  const s = STATUS[status] ?? { color: 'gray', label: status };
  return (
    <Badge variant="light" color={s.color} size="sm">
      {s.label}
    </Badge>
  );
}

/**
 * The BS year's month lengths with where each comes from (hajiri/core/bs_months.py): official months are checked against
 * a Government of Nepal source, projected ones have none yet (payroll asks for a reason before paying them). Platform
 * administrators propose corrections here; a second one approves them in Approvals.
 */
export function BsCalendarPanel({ year }) {
  const q = useQuery(() => shiftApi.bsCalendarMonths(year), [year]);
  const cal = useQuery(() => shiftApi.bsCalendar(), []);
  const [open, setOpen] = useState(false);
  const [proposing, setProposing] = useState(false);
  if (q.error) return <ErrorState error={q.error} title="Could not load the BS calendar" onRetry={q.reload} compact />;
  const months = q.data?.months ?? [];
  if (!months.length) return null;
  const counts = months.reduce((a, m) => ({ ...a, [m.status]: (a[m.status] ?? 0) + 1 }), {});
  const canCorrect = !!cal.data?.canCorrect;
  return (
    <Paper withBorder p="md">
      <Stack gap={8}>
        <Group justify="space-between" wrap="nowrap" align="flex-start">
          <Stack gap={2} style={{ minWidth: 0 }}>
            <Text size="sm" fw={600}>
              BS {year} month lengths
            </Text>
            <Text size="xs" c="dimmed">
              {Object.entries(counts)
                .map(([s, n]) => `${n} ${(STATUS[s]?.label ?? s).toLowerCase()}`)
                .join(', ')}
              . Projected months have no official source yet; their dates may change.
            </Text>
          </Stack>
          <Group gap={4} wrap="nowrap">
            <Button size="compact-xs" variant="subtle" onClick={() => setOpen((v) => !v)}>
              {open ? 'Hide months' : 'Show months'}
            </Button>
            {canCorrect ? (
              <Button size="compact-xs" variant="light" onClick={() => setProposing(true)}>
                Propose a correction
              </Button>
            ) : null}
          </Group>
        </Group>
        {/* Mantine 9 opens a Collapse with `expanded` (it ignores `in`, so the months never showed). */}
        <Collapse expanded={open}>
          <Table.ScrollContainer minWidth={560}>
            <Table verticalSpacing={4} fz="sm">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Month</Table.Th>
                  <Table.Th>Days</Table.Th>
                  <Table.Th>Dates</Table.Th>
                  <Table.Th>Status</Table.Th>
                  <Table.Th>Source</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {months.map((m) => (
                  <Table.Tr key={m.bsMonth}>
                    <Table.Td>{m.label}</Table.Td>
                    <Table.Td>{m.days}</Table.Td>
                    <Table.Td>
                      {m.startAd} to {m.endAd}
                    </Table.Td>
                    <Table.Td>
                      <StatusBadge status={m.status} />
                    </Table.Td>
                    <Table.Td>
                      <Text size="xs" title={m.note ?? ''}>
                        {m.sourceUrl ? (
                          <Anchor href={m.sourceUrl} target="_blank" rel="noreferrer" size="xs">
                            {m.sourceRef ?? 'Source'}
                          </Anchor>
                        ) : (
                          (m.sourceRef ?? '—')
                        )}
                      </Text>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        </Collapse>
        {canCorrect ? <Corrections /> : null}
      </Stack>
      <ProposeModal
        opened={proposing}
        months={months}
        onClose={() => setProposing(false)}
        onDone={() => {
          setProposing(false);
          q.reload();
        }}
      />
    </Paper>
  );
}

function Corrections() {
  const q = useQuery(() => shiftApi.bsCorrections(), []);
  const rows = (q.data?.corrections ?? []).slice(0, 5);
  if (q.error) return <ErrorState error={q.error} title="Could not load calendar corrections" onRetry={q.reload} compact />;
  if (!rows.length) return null;
  const withdraw = async (id) => {
    try {
      await shiftApi.cancelBsCorrection(id);
      toast.ok('Correction withdrawn');
      q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack gap={4}>
      <Text size="xs" fw={600}>
        Recent corrections
      </Text>
      {rows.map((c) => (
        <Group key={c.id} justify="space-between" wrap="nowrap" gap="sm">
          <Text size="xs" style={{ minWidth: 0 }}>
            {c.summary} ({CORRECTION_STATUS[c.status] ?? c.status}, proposed by {c.requestedByName ?? 'someone'}
            {c.decidedByName && c.status !== 'cancelled' ? `, decided by ${c.decidedByName}` : ''})
          </Text>
          {c.status === 'pending' ? (
            <Button size="compact-xs" variant="subtle" color="gray" onClick={() => withdraw(c.id)}>
              Withdraw
            </Button>
          ) : null}
        </Group>
      ))}
    </Stack>
  );
}

function impactLines(r) {
  const out = [];
  if (r.relabelled) out.push(`${r.relabelled.days} days from ${dualDate(r.relabelled.from)} get another BS date.`);
  const p = r.periods ?? {};
  if (p.unlockedTotal) out.push(`${p.unlockedTotal} payroll ${p.unlockedTotal === 1 ? 'period is' : 'periods are'} regenerated.`);
  if (p.lockedTotal)
    out.push(
      `${p.lockedTotal} locked payroll ${p.lockedTotal === 1 ? 'period stays' : 'periods stay'} as locked (${r.payslips} payslips).`,
    );
  if (r.attendanceDays?.unlocked) out.push(`${r.attendanceDays.unlocked} attendance days are recalculated.`);
  if (r.attendanceDays?.locked) out.push(`${r.attendanceDays.locked} locked attendance days stay as they are.`);
  if (r.holidaysTotal) out.push(`${r.holidaysTotal} holidays fall on moved days: HR reviews them.`);
  if (!out.length) out.push('No dates move: only the status or source changes.');
  return out;
}

function ProposeModal({ opened, months, onClose, onDone }) {
  const [month, setMonth] = useState(null);
  const [days, setDays] = useState('');
  const [status, setStatus] = useState('official');
  const [sourceRef, setSourceRef] = useState('');
  const [sourceUrl, setSourceUrl] = useState('');
  const [reason, setReason] = useState('');
  const [report, setReport] = useState(null);
  const [busy, setBusy] = useState(false);
  const chosen = months.find((m) => String(m.bsMonth) === month);
  const body = () => [
    {
      bsYear: chosen.bsYear,
      bsMonth: chosen.bsMonth,
      ...(days !== '' && Number(days) !== chosen.days ? { days: Number(days) } : {}),
      ...(status !== chosen.status ? { status } : {}),
      ...(sourceRef.trim() ? { sourceRef: sourceRef.trim() } : {}),
      ...(sourceUrl.trim() ? { sourceUrl: sourceUrl.trim() } : {}),
    },
  ];
  const close = () => {
    setMonth(null);
    setDays('');
    setStatus('official');
    setSourceRef('');
    setSourceUrl('');
    setReason('');
    setReport(null);
    onClose();
  };
  const run = async (fn) => {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const preview = () => run(async () => setReport((await shiftApi.previewBsCorrection(body())).report));
  const propose = () =>
    run(async () => {
      await shiftApi.proposeBsCorrection(body(), reason.trim());
      toast.ok('Sent for approval: a second platform administrator decides it in Approvals.');
      close();
      onDone();
    });
  return (
    <Modal opened={opened} onClose={close} title="Propose a BS calendar correction" centered size="lg">
      <Stack>
        <Text size="sm" c="dimmed">
          The calendar is shared by every company on this server. Name the official source (the Rajpatra notice or the approved patro).
          Nothing changes until a second platform administrator approves; locked payroll is never rewritten.
        </Text>
        <Select
          label="Month"
          data={months.map((m) => ({
            value: String(m.bsMonth),
            label: `${m.label} (${m.days} days, ${STATUS[m.status]?.label ?? m.status})`,
          }))}
          value={month}
          onChange={(v) => {
            setMonth(v);
            setReport(null);
            const m = months.find((x) => String(x.bsMonth) === v);
            setDays(m ? m.days : '');
          }}
        />
        {chosen ? (
          <>
            <Group grow>
              <NumberInput
                label="Days"
                min={29}
                max={32}
                value={days}
                onChange={(v) => {
                  setDays(v);
                  setReport(null);
                }}
              />
              <Select
                label="Status"
                allowDeselect={false}
                data={Object.entries(STATUS).map(([value, s]) => ({ value, label: s.label }))}
                value={status}
                onChange={(v) => {
                  setStatus(v);
                  setReport(null);
                }}
              />
            </Group>
            <TextInput
              label="Source"
              placeholder="e.g. Nepal Rajpatra Part 5, Vol 76 No ..."
              value={sourceRef}
              onChange={(e) => setSourceRef(e.currentTarget.value)}
            />
            <TextInput
              label="Source link"
              placeholder="https://www.moha.gov.np/..."
              value={sourceUrl}
              onChange={(e) => setSourceUrl(e.currentTarget.value)}
            />
            <Textarea
              label="Reason"
              required
              minLength={10}
              maxLength={1000}
              autosize
              minRows={2}
              value={reason}
              onChange={(e) => setReason(e.currentTarget.value)}
            />
          </>
        ) : null}
        {report ? (
          <Paper withBorder p="sm">
            <Stack gap={4}>
              <Text size="sm" fw={600}>
                Impact
              </Text>
              {report.diff.slice(0, 3).map((d) => (
                <Text key={`${d.bsYear}-${d.bsMonth}`} size="xs">
                  {d.label}: {d.before.days} → {d.after.days} days, {d.before.status} → {d.after.status}, starts {d.after.startAd}
                </Text>
              ))}
              {report.monthsChanged > 3 ? (
                <Text size="xs" c="dimmed">
                  and {report.monthsChanged - 3} more months whose dates move.
                </Text>
              ) : null}
              {impactLines(report).map((l) => (
                <Text key={l} size="xs">
                  {l}
                </Text>
              ))}
            </Stack>
          </Paper>
        ) : null}
        <Group justify="flex-end">
          <Button variant="default" onClick={close}>
            Cancel
          </Button>
          <Button variant="light" onClick={preview} loading={busy} disabled={!chosen}>
            Preview impact
          </Button>
          <Button onClick={propose} loading={busy} disabled={!report || reason.trim().length < 10}>
            Send for approval
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
