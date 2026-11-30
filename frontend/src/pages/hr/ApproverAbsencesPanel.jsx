import { Button, Group, Modal, Select, Stack, Text, TextInput, Title } from '@mantine/core';
import { IconUserShare } from '@tabler/icons-react';
import { useState } from 'react';
import { flows } from '../../api/flows';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { StatusPill } from '../../components/StatusBadge';
import { absenceState, currentReplacements, delegationState, replacementForm, replacementReady, WINDOWS } from '../../lib/approverAbsence';
import { dualDate, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

function Bs({ date }) {
  if (!date) return '—';
  const d = dualDate(date);
  return (
    <div>
      <Text size="sm" className="num">
        {d.bs}
      </Text>
      <Text size="xs" c="dimmed" className="num">
        {d.ad}
      </Text>
    </div>
  );
}

/** Set replacement: HR names who approves for an approver between two dates (an approver delegation). */
function ReplacementDialog({ form, users, onClose, onDone }) {
  const [f, setF] = useState(form);
  const [busy, setBusy] = useState(false);
  const [key, setKey] = useState(form);
  if (form !== key) {
    setKey(form);
    setF(form);
  }
  const active = (users ?? []).filter((u) => u.status === 'active');
  const set = (patch) => setF((x) => ({ ...x, ...patch }));
  const save = async () => {
    if (!f || !replacementReady(f)) return;
    setBusy(true);
    try {
      await flows.addDelegate({
        userId: f.userId,
        delegateId: f.delegateId,
        from: f.from,
        to: f.to,
        ...(f.note?.trim() ? { note: f.note.trim() } : {}),
      });
      toast.ok('The replacement approves for them on those days, including requests already waiting.');
      onDone();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!form} onClose={onClose} title="Set replacement" size="md">
      {f ? (
        <Stack gap="sm">
          <Select
            label="Approver"
            placeholder="Choose a person"
            searchable
            required
            value={f.userId}
            onChange={(v) => set({ userId: v })}
            data={active.map((u) => ({ value: u.id, label: u.name }))}
            nothingFoundMessage="Nobody found"
          />
          <Select
            label="Replacement"
            placeholder="Choose a person"
            searchable
            required
            value={f.delegateId}
            onChange={(v) => set({ delegateId: v })}
            data={active.filter((u) => u.id !== f.userId).map((u) => ({ value: u.id, label: u.name }))}
            nothingFoundMessage="Nobody found"
          />
          <Group grow>
            <DateField label="From" required value={f.from} onChange={(v) => set({ from: v })} />
            <DateField label="To" required value={f.to} onChange={(v) => set({ to: v })} />
          </Group>
          <TextInput label="Note" maxLength={300} value={f.note ?? ''} onChange={(e) => set({ note: e.currentTarget.value })} />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              Back
            </Button>
            <Button onClick={() => void save()} loading={busy} disabled={!replacementReady(f)}>
              Set replacement
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}

/**
 * Settings › Approvals › Absences (EV-15), as RigoHR's Approver Absence: absent approvers, replacement approvers, the
 * replacement history and End substitution.
 */
export function ApproverAbsencesPanel({ users }) {
  const [days, setDays] = useState('30');
  const absences = useQuery(() => flows.absences(Number(days)), [days]);
  const current = useQuery(() => flows.delegates(true), []);
  const history = useQuery(() => flows.delegateHistory(), []);
  const [form, setForm] = useState(null);
  const [ending, setEnding] = useState(null);
  const reload = () => {
    void absences.reload();
    void current.reload();
    void history.reload();
  };
  const end = async (id) => {
    setEnding(id);
    try {
      await flows.cancelDelegate(id);
      toast.ok('Substitution ended. Their approvals go back to them from now on.');
      reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setEnding(null);
    }
  };
  const replacements = currentReplacements(current.data?.delegates, todayNpt());
  return (
    <Stack gap="lg">
      <Group justify="space-between" wrap="wrap" align="flex-end">
        <Text size="sm" c="dimmed" maw={640}>
          Approvers with full-day leave coming up. While a replacement is set, requests that would go to the approver go to the replacement,
          including requests already waiting.
        </Text>
        <Group gap="sm" align="flex-end">
          <Select label="Show" value={days} onChange={(v) => setDays(v ?? '30')} data={WINDOWS} w={160} allowDeselect={false} />
          <Button leftSection={<IconUserShare size={16} stroke={1.6} />} onClick={() => setForm(replacementForm(null))}>
            Set replacement
          </Button>
        </Group>
      </Group>
      <Stack gap="xs">
        <Title order={3} size="h5">
          Absent approvers
        </Title>
        <DataTable
          rows={absences.data?.absences ?? []}
          rowKey={(r) => r.leaveId}
          caption="Absent approvers"
          loading={absences.loading}
          error={absences.error}
          onRetry={() => void absences.reload()}
          emptyTitle="No approvers away"
          emptyHint="Approvers with approved or requested full-day leave in this period appear here."
          columnsId="absent-approvers"
          columns={[
            {
              key: 'name',
              header: 'Approver',
              render: (r) => (
                <div>
                  <Text size="sm" fw={500}>
                    {r.name}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {r.approves.join(', ')}
                  </Text>
                </div>
              ),
            },
            { key: 'from', header: 'From', render: (r) => <Bs date={r.from} /> },
            { key: 'to', header: 'To', render: (r) => <Bs date={r.to} /> },
            { key: 'days', header: 'Days', render: (r) => r.days },
            {
              key: 'state',
              header: 'State',
              render: (r) => <StatusPill tone={absenceState(r.state).tone}>{absenceState(r.state).label}</StatusPill>,
            },
            {
              key: 'delegate',
              header: 'Replacement',
              render: (r) =>
                r.delegate ? (
                  <div>
                    <Text size="sm">{r.delegate.name}</Text>
                    {!r.delegate.covers ? (
                      <Text size="xs" c="dimmed">
                        Covers part of the leave
                      </Text>
                    ) : null}
                  </div>
                ) : (
                  <Text size="sm" c="dimmed">
                    None
                  </Text>
                ),
            },
            {
              key: 'actions',
              header: '',
              hideable: false,
              render: (r) =>
                r.delegate ? (
                  <Button
                    size="xs"
                    variant="default"
                    loading={ending === r.delegate.delegationId}
                    onClick={() => void end(r.delegate.delegationId)}
                  >
                    End substitution
                  </Button>
                ) : (
                  <Button size="xs" onClick={() => setForm(replacementForm(r))}>
                    Set replacement
                  </Button>
                ),
            },
          ]}
        />
      </Stack>
      <Stack gap="xs">
        <Title order={3} size="h5">
          Replacement approvers
        </Title>
        <DataTable
          rows={replacements}
          rowKey={(r) => r.id}
          caption="Replacement approvers"
          loading={current.loading}
          error={current.error}
          onRetry={() => void current.reload()}
          emptyTitle="No replacements set"
          emptyHint="Replacements running now or set for later appear here."
          columnsId="replacement-approvers"
          columns={[
            { key: 'user', header: 'Approver', render: (r) => r.user_name },
            { key: 'delegate', header: 'Replacement', render: (r) => r.delegate_name },
            { key: 'from', header: 'From', render: (r) => <Bs date={r.from_date} /> },
            { key: 'to', header: 'To', render: (r) => <Bs date={r.to_date} /> },
            { key: 'note', header: 'Note', render: (r) => r.note || '—' },
            {
              key: 'actions',
              header: '',
              hideable: false,
              render: (r) => (
                <Button size="xs" variant="default" loading={ending === r.id} onClick={() => void end(r.id)}>
                  End substitution
                </Button>
              ),
            },
          ]}
        />
      </Stack>
      <Stack gap="xs">
        <Title order={3} size="h5">
          Replacement history
        </Title>
        <DataTable
          rows={history.data?.delegations ?? []}
          rowKey={(r) => r.id}
          caption="Replacement history"
          loading={history.loading}
          error={history.error}
          onRetry={() => void history.reload()}
          emptyTitle="No replacements yet"
          emptyHint="Every replacement, ended or not, is kept here."
          columnsId="replacement-history"
          columns={[
            { key: 'user', header: 'Approver', render: (r) => r.userName },
            { key: 'delegate', header: 'Replacement', render: (r) => r.delegateName },
            { key: 'from', header: 'From', render: (r) => <Bs date={r.from} /> },
            { key: 'to', header: 'To', render: (r) => <Bs date={r.to} /> },
            {
              key: 'state',
              header: 'State',
              render: (r) => <StatusPill tone={delegationState(r.state).tone}>{delegationState(r.state).label}</StatusPill>,
            },
            { key: 'note', header: 'Note', render: (r) => r.note || '—' },
            { key: 'setBy', header: 'Set by', render: (r) => r.setBy ?? '—' },
          ]}
        />
      </Stack>
      <ReplacementDialog
        form={form}
        users={users}
        onClose={() => setForm(null)}
        onDone={() => {
          setForm(null);
          reload();
        }}
      />
    </Stack>
  );
}
