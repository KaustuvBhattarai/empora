import { Alert, Badge, Button, Group, Modal, SegmentedControl, Stack, Text, Textarea, Tooltip } from '@mantine/core';
import { IconCheck, IconInfoCircle, IconX } from '@tabler/icons-react';
import { useState } from 'react';
import { devices as devApi } from '../../api';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { fmtAd, fmtTime, relativeTime } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const ICON = { size: 16, stroke: 1.6 };

/** Why the gateway held a punch back, and what HR should check before accepting it. */
const REASON = {
  future: {
    label: 'Clock ahead',
    color: 'orange',
    hint: 'The terminal sent a time later than now. Its clock is probably wrong: reject the punch and record the real time as a correction.',
  },
  stale: {
    label: 'Older than the window',
    color: 'blue',
    hint: 'Older than the gateway accepts without review, often a backlog from a terminal that was offline. Accept it if the terminal really was offline then.',
  },
  locked: {
    label: 'Payroll locked',
    color: 'red',
    hint: 'The day is locked by payroll, so the punch cannot change it. Reject it, or unlock the period first if the payslip must change.',
  },
};

function days(ms) {
  return Math.round(Number(ms) / 86_400_000);
}

function detailOf(p) {
  const d = p.detail ?? {};
  if (p.reason === 'future' && d.skewMs) return `${Math.round(Number(d.skewMs) / 60_000)} min ahead of the server`;
  if (p.reason === 'stale' && d.ageMs) return `${days(d.ageMs)} days old (window ${d.maxAgeDays ?? '?'} days)`;
  return null;
}

/**
 * Punches the device gateway held back instead of counting (SEC-B-05): from a terminal whose clock is ahead, older than
 * the backlog window, or on a day payroll has locked. Nothing here is in anyone's attendance until it is accepted.
 */
export default function PunchQuarantinePage() {
  const [status, setStatus] = useState('pending');
  const q = useQuery(() => devApi.quarantine({ status }), [status]);
  const [selected, setSelected] = useState(new Set());
  const [busy, setBusy] = useState(false);
  const [reject, setReject] = useState(null);
  const [note, setNote] = useState('');
  const rows = q.data?.punches ?? [];
  const counts = q.data?.counts ?? { pending: 0, accepted: 0, rejected: 0 };

  const reload = async () => {
    setSelected(new Set());
    await q.reload();
  };
  const acceptOne = async (p) => {
    setBusy(true);
    try {
      const r = await devApi.acceptPunch(p.id);
      toast.ok(r.duplicate ? 'Already recorded at that time; marked as accepted.' : 'Punch accepted and the day recalculated.');
      await reload();
    } catch (e) {
      toast.err(e, 'Punch not accepted');
    } finally {
      setBusy(false);
    }
  };
  const acceptSelected = async () => {
    setBusy(true);
    try {
      const r = await devApi.acceptPunches([...selected]);
      const failed = r.results.filter((x) => x.error);
      if (failed.length)
        toast.err(new Error(`${r.accepted} accepted, ${failed.length} not: ${failed[0].error}`), 'Some punches not accepted');
      else toast.ok(`${r.accepted} punches accepted.`);
      await reload();
    } catch (e) {
      toast.err(e, 'Punches not accepted');
    } finally {
      setBusy(false);
    }
  };
  const doReject = async () => {
    if (!reject || !note.trim()) return;
    setBusy(true);
    try {
      await devApi.rejectPunch(reject.id, note.trim());
      toast.ok('Punch rejected. It stays on record but never counts.');
      setReject(null);
      setNote('');
      await reload();
    } catch (e) {
      toast.err(e, 'Punch not rejected');
    } finally {
      setBusy(false);
    }
  };

  const columns = [
    {
      key: 'who',
      header: 'Employee',
      render: (p) =>
        p.employee_id ? (
          <>
            <Text size="sm" fw={500}>
              {p.name_en}
            </Text>
            <Text size="xs" c="dimmed">
              {p.emp_code} · PIN {p.device_user_pin}
            </Text>
          </>
        ) : (
          <>
            <Text size="sm" c="dimmed">
              Not mapped
            </Text>
            <Text size="xs" c="dimmed" ff="monospace">
              PIN {p.device_user_pin}
            </Text>
          </>
        ),
    },
    {
      key: 'when',
      header: 'Punch',
      render: (p) => (
        <>
          <Text size="sm">{fmtAd(p.local_date)}</Text>
          <Text size="xs" c="dimmed" className="num">
            {fmtTime(p.punched_at)} ({p.direction}, {p.verify_mode})
          </Text>
        </>
      ),
    },
    {
      key: 'reason',
      header: 'Held because',
      render: (p) => {
        const r = REASON[p.reason] ?? { label: p.reason, color: 'gray', hint: '' };
        return (
          <Stack gap={2}>
            <Tooltip label={r.hint} multiline w={300} withinPortal>
              <Badge variant="light" color={r.color} size="sm" style={{ cursor: 'help' }}>
                {r.label}
              </Badge>
            </Tooltip>
            {detailOf(p) ? (
              <Text size="xs" c="dimmed">
                {detailOf(p)}
              </Text>
            ) : null}
          </Stack>
        );
      },
    },
    {
      key: 'device',
      header: 'Terminal',
      render: (p) => (
        <>
          <Text size="sm">{p.device_name ?? 'Unnamed terminal'}</Text>
          <Text size="xs" c="dimmed" ff="monospace">
            {p.device_sn}
          </Text>
        </>
      ),
    },
    {
      key: 'received',
      header: 'Received',
      render: (p) => (
        <Text size="sm" c="dimmed">
          {relativeTime(p.received_at)}
        </Text>
      ),
    },
  ];
  if (status === 'pending') {
    columns.push({
      key: 'a',
      header: '',
      align: 'right',
      render: (p) => (
        <Group gap={4} justify="flex-end" wrap="nowrap">
          <Button size="xs" variant="default" leftSection={<IconCheck {...ICON} />} loading={busy} onClick={() => void acceptOne(p)}>
            Accept
          </Button>
          <Button size="xs" variant="subtle" color="red" leftSection={<IconX {...ICON} />} onClick={() => setReject(p)}>
            Reject
          </Button>
        </Group>
      ),
    });
  } else {
    columns.push({
      key: 'decision',
      header: 'Decision',
      render: (p) => (
        <>
          <StatusBadge status={p.status} />
          <Text size="xs" c="dimmed">
            {p.decided_by_name ?? ''}
            {p.decided_at ? `, ${relativeTime(p.decided_at)}` : ''}
          </Text>
          {p.decision_note ? (
            <Text size="xs" c="dimmed">
              “{p.decision_note}”
            </Text>
          ) : null}
        </>
      ),
    });
  }

  return (
    <Stack gap="lg">
      <PageHeader
        title="Punch review"
        back={{ to: '/attendance', label: 'Attendance' }}
        subtitle="Punches the device gateway held back instead of counting. They are not in anyone's attendance until you accept them; rejected punches stay on record."
      />
      <Alert variant="light" color="blue" icon={<IconInfoCircle {...ICON} />}>
        Accepting a punch adds it to attendance and recalculates the day. A punch on a day locked by payroll cannot be accepted until the
        period is unlocked, and a punch from a terminal whose clock is ahead cannot be accepted while it is still in the future.
      </Alert>
      <SegmentedControl
        w="fit-content"
        value={status}
        onChange={(v) => {
          setStatus(v);
          setSelected(new Set());
        }}
        data={[
          { value: 'pending', label: `Waiting (${counts.pending})` },
          { value: 'accepted', label: `Accepted (${counts.accepted})` },
          { value: 'rejected', label: `Rejected (${counts.rejected})` },
        ]}
      />
      <DataTable
        rows={rows}
        rowKey={(p) => p.id}
        loading={q.loading}
        error={q.error}
        emptyTitle={status === 'pending' ? 'No punches waiting for review' : `No ${status} punches`}
        emptyHint={status === 'pending' ? 'Punches the gateway holds back appear here.' : undefined}
        selectable={status === 'pending'}
        selected={selected}
        onSelect={setSelected}
        bulkBar={
          <Button size="xs" leftSection={<IconCheck {...ICON} />} loading={busy} onClick={() => void acceptSelected()}>
            Accept selected
          </Button>
        }
        columns={columns}
      />

      <Modal opened={!!reject} onClose={() => setReject(null)} title="Reject this punch" centered>
        <Stack>
          <Text size="sm" c="dimmed">
            The punch stays on record but never counts in attendance. Say why, for whoever looks at it later.
          </Text>
          <Textarea
            label="Note"
            required
            autosize
            minRows={2}
            maxLength={500}
            value={note}
            onChange={(e) => setNote(e.currentTarget.value)}
            placeholder="Terminal clock was a day ahead; correction recorded"
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setReject(null)}>
              Cancel
            </Button>
            <Button color="red" loading={busy} disabled={!note.trim()} onClick={() => void doReject()}>
              Reject punch
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
