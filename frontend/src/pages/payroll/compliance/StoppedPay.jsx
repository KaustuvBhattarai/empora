import { Button, Group, Modal, Radio, SegmentedControl, Select, Stack, Text, Textarea, TextInput } from '@mantine/core';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { pay } from '../../../api/pay';
import { DateField } from '../../../components/BsDatePicker';
import { DataTable } from '../../../components/DataTable';
import { EmployeePicker } from '../../../components/EmployeePicker';
import { StatusPill } from '../../../components/StatusBadge';
import { fmtAd, todayNpt } from '../../../lib/format';
import { toast } from '../../../lib/toast';
import { useQuery } from '../../../lib/useQuery';

const CATEGORIES = [
  { value: 'leave_of_absence', label: 'Leave of absence' },
  { value: 'suspension', label: 'Suspension' },
];

const STATE = {
  pending: { tone: 'warning', label: 'Waiting for approval' },
  active: { tone: 'danger', label: 'Stopped' },
  resumed: { tone: 'success', label: 'Resumed' },
  cancelled: { tone: 'neutral', label: 'Cancelled' },
  rejected: { tone: 'neutral', label: 'Rejected' },
};

/**
 * Rigo's Stop Pay: category, the career event it came from, reason, start date, effect on the service period and a
 * note. `initial` pre-fills it (from a suspension or leave of absence just recorded on the employee's career).
 */
export function StopPaySheet({ opened, onClose, onSaved, initial }) {
  const blank = () => ({
    employeeId: initial?.employeeId ?? null,
    category: initial?.category ?? 'suspension',
    reason: '',
    from: initial?.from ?? todayNpt(),
    deductService: 'no',
    note: '',
  });
  const [form, setForm] = useState(blank);
  const [busy, setBusy] = useState(false);
  const [seen, setSeen] = useState(initial);
  if (seen !== initial) {
    setSeen(initial);
    setForm(blank());
  }
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const save = async () => {
    if (!form.employeeId) return toast.err('Choose the employee.');
    if (!form.reason.trim()) return toast.err('Give the reason.');
    setBusy(true);
    try {
      const r = await pay.stop({
        employeeId: form.employeeId,
        category: form.category,
        reason: form.reason.trim(),
        from: form.from,
        deductService: form.deductService === 'yes',
        note: form.note.trim() || null,
        ...(initial?.careerEventId ? { careerEventId: initial.careerEventId } : {}),
      });
      toast.ok(r.pending ? 'Sent for approval. Pay stops once it is approved.' : `Pay stopped from ${fmtAd(form.from)}.`);
      setForm(blank());
      onSaved?.();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title="Stop pay" centered size="lg">
      <Stack>
        <EmployeePicker value={form.employeeId} onChange={(v) => set({ employeeId: v })} required disabled={!!initial?.employeeId} />
        <Group grow align="flex-start">
          <Select
            label="Category"
            data={CATEGORIES}
            value={form.category}
            onChange={(v) => v && set({ category: v })}
            allowDeselect={false}
          />
          <DateField label="Stop from" value={form.from} onChange={(v) => set({ from: v })} required />
        </Group>
        <TextInput label="Reason" required value={form.reason} onChange={(e) => set({ reason: e.currentTarget.value })} />
        <Radio.Group
          label="Effect on service period"
          value={form.deductService}
          onChange={(v) => set({ deductService: v })}
          description="Deducted days are left out of the service period, including the festival allowance's months of service."
        >
          <Group mt={6}>
            <Radio value="no" label="Not deducted" />
            <Radio value="yes" label="Deduct the stopped days" />
          </Group>
        </Radio.Group>
        <Textarea label="Note" autosize minRows={2} value={form.note} onChange={(e) => set({ note: e.currentTarget.value })} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button color="red" onClick={save} loading={busy}>
            Stop pay
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function ResumeSheet({ stop, onClose, onSaved }) {
  const [from, setFrom] = useState(todayNpt());
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const r = await pay.resumeStop(stop.id, { from, note: note.trim() || null });
      toast.ok(
        r.insideLockedPay
          ? `Pay resumes from ${fmtAd(from)}. Some of those days are in a locked pay run: pay them with a one-time input.`
          : `Pay resumes from ${fmtAd(from)}.`,
      );
      onSaved();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!stop} onClose={onClose} title={stop ? `Resume ${stop.name}'s pay` : ''} centered>
      {stop ? (
        <Stack>
          <Text size="sm">Stopped from {fmtAd(stop.from)}. Pay resumes from the date below; the stopped days are not paid.</Text>
          <DateField label="Resume from" value={from} onChange={setFrom} required />
          <Textarea label="Note" autosize minRows={2} value={note} onChange={(e) => setNote(e.currentTarget.value)} />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button onClick={save} loading={busy}>
              Resume pay
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}

function CancelSheet({ stop, onClose, onSaved }) {
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const save = async () => {
    if (!reason.trim()) return toast.err('Give the reason for cancelling.');
    setBusy(true);
    try {
      await pay.cancelStop(stop.id, reason.trim());
      toast.ok('Stop cancelled.');
      setReason('');
      onSaved();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!stop} onClose={onClose} title="Cancel this stop?" centered>
      <Stack>
        <Text size="sm">The stop is removed as if it had never been made. Once a locked pay run has used it, resume it instead.</Text>
        <TextInput label="Reason" required value={reason} onChange={(e) => setReason(e.currentTarget.value)} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Keep it
          </Button>
          <Button color="red" onClick={save} loading={busy}>
            Cancel stop
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** Rigo's Current, History and Cancelled stops: `view` is stopped or history. */
export function StoppedPay({ view, adding, onAdded }) {
  const [past, setPast] = useState('history');
  const tab = view === 'stopped' ? 'stopped' : past;
  const q = useQuery(() => pay.stops({ tab }), [tab]);
  const [resume, setResume] = useState(null);
  const [cancel, setCancel] = useState(null);
  const reload = () => void q.reload();
  const columns = [
    {
      key: 'emp',
      header: 'Employee',
      render: (s) => (
        <>
          <Text size="sm" fw={500} component={Link} to={`/employees/${s.employeeId}?tab=pay`}>
            {s.name}
          </Text>
          <Text size="xs" c="dimmed">
            {s.empCode} · {s.categoryLabel}
          </Text>
        </>
      ),
    },
    { key: 'from', header: 'Stopped from', render: (s) => fmtAd(s.from) },
    { key: 'resumed', header: 'Resumed from', render: (s) => (s.resumedFrom ? fmtAd(s.resumedFrom) : '—') },
    { key: 'months', header: 'Months', align: 'right', render: (s) => <span className="num">{s.months}</span> },
    { key: 'service', header: 'Service days', render: (s) => (s.deductService ? 'Deducted' : 'Not deducted') },
    {
      key: 'note',
      header: 'Note',
      render: (s) => (
        <>
          <Text size="sm" lineClamp={2}>
            {s.reason}
          </Text>
          {s.note || s.cancelReason ? (
            <Text size="xs" c="dimmed" lineClamp={2}>
              {s.cancelReason ?? s.note}
            </Text>
          ) : null}
        </>
      ),
    },
    { key: 'state', header: 'State', render: (s) => <StatusPill tone={STATE[s.status].tone}>{STATE[s.status].label}</StatusPill> },
    {
      key: 'act',
      header: '',
      align: 'right',
      render: (s) =>
        view !== 'stopped' ? null : (
          <Group gap={6} justify="flex-end" wrap="nowrap">
            {s.status === 'active' ? (
              <Button size="xs" variant="light" onClick={() => setResume(s)}>
                Resume
              </Button>
            ) : null}
            <Button size="xs" variant="subtle" color="gray" onClick={() => setCancel(s)}>
              Cancel
            </Button>
          </Group>
        ),
    },
  ];
  return (
    <Stack gap="md">
      {view === 'history' ? (
        <SegmentedControl
          value={past}
          onChange={setPast}
          w="fit-content"
          data={[
            { value: 'history', label: 'Resumed' },
            { value: 'cancelled', label: 'Cancelled' },
          ]}
        />
      ) : null}
      <DataTable
        rows={q.data?.stops ?? []}
        rowKey={(s) => s.id}
        loading={q.loading}
        error={q.error}
        columns={columns}
        emptyTitle={view === 'stopped' ? 'Nobody’s pay is stopped' : 'Nothing here'}
        {...(view === 'stopped'
          ? { emptyHint: 'Stop pay for a leave of absence or a suspension; resume it when the person returns.' }
          : {})}
      />
      <StopPaySheet
        opened={adding}
        onClose={() => onAdded(false)}
        onSaved={() => {
          onAdded(true);
          reload();
        }}
      />
      <ResumeSheet stop={resume} onClose={() => setResume(null)} onSaved={reload} />
      <CancelSheet stop={cancel} onClose={() => setCancel(null)} onSaved={reload} />
    </Stack>
  );
}
