import { Button, Group, Modal, Select, Stack, Text, Textarea, Title } from '@mantine/core';
import { IconCheck, IconReplace } from '@tabler/icons-react';
import { useState } from 'react';
import { flows } from '../../api/flows';
import { DataTable } from '../../components/DataTable';
import { changeSummary, reasonText, replacementOptions, replaceReady } from '../../lib/approverReview';
import { dualDate, fmtTime, nptDateOf } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

/** Replace approver: the person is swapped out of flow steps, groups, delegations and waiting requests in one go. */
function ReplaceDialog({ open, from, users, onClose, onDone }) {
  const [fromUserId, setFrom] = useState(from ?? null);
  const [toUserId, setTo] = useState(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [keyFrom, setKeyFrom] = useState(from);
  if (from !== keyFrom) {
    setKeyFrom(from);
    setFrom(from ?? null);
    setTo(null);
  }
  const ready = replaceReady({ fromUserId, toUserId, note });
  const close = () => {
    setTo(null);
    setNote('');
    onClose();
  };
  const save = async () => {
    if (!ready) return;
    setBusy(true);
    try {
      const r = await flows.replaceApprover({ fromUserId, toUserId, note: note.trim() });
      toast.ok(`Replaced in ${changeSummary(r.changes).toLowerCase()}.`);
      setTo(null);
      setNote('');
      onDone();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={open} onClose={close} title="Replace approver" size="md">
      <Stack gap="sm">
        <Text size="sm" c="dimmed">
          The replacement takes their place in every flow step and group that names them, in their active delegations and in the requests
          waiting for them. The change is kept in the update history.
        </Text>
        <Select
          label="Current approver"
          placeholder="Choose a person"
          searchable
          required
          value={fromUserId}
          onChange={(v) => {
            setFrom(v);
            if (v === toUserId) setTo(null);
          }}
          data={(users ?? []).map((u) => ({ value: u.id, label: u.status === 'active' ? u.name : `${u.name} (switched off)` }))}
          nothingFoundMessage="Nobody found"
        />
        <Select
          label="Replacement"
          placeholder="Choose a person"
          searchable
          required
          value={toUserId}
          onChange={setTo}
          data={replacementOptions(users, fromUserId)}
          nothingFoundMessage="Nobody found"
        />
        <Textarea
          label="Note"
          description="Why, in a few words."
          required
          autosize
          minRows={2}
          maxLength={500}
          value={note}
          onChange={(e) => setNote(e.currentTarget.value)}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={close}>
            Back
          </Button>
          <Button onClick={() => void save()} loading={busy} disabled={!ready}>
            Replace approver
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** Keep: the approver stays where they are; the review is recorded and they leave the list until something changes. */
function KeepDialog({ row, onClose, onDone }) {
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      await flows.keepApprover({ userId: row.userId, note: note.trim() });
      toast.ok(`${row.name} stays an approver.`);
      setNote('');
      onDone();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!row} onClose={onClose} title="Keep as approver" size="md">
      {row ? (
        <Stack gap="sm">
          <Text size="sm">{row.name} stays in the flows, groups and requests that name them.</Text>
          <Textarea
            label="Note"
            required
            autosize
            minRows={2}
            maxLength={500}
            value={note}
            onChange={(e) => setNote(e.currentTarget.value)}
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              Back
            </Button>
            <Button onClick={() => void save()} loading={busy} disabled={note.trim().length < 3}>
              Keep
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}

/**
 * Settings › Approvals › Approver review (EV-14), as RigoHR's Approver Update: approvers to review, Replace approver and
 * the update history.
 */
export function ApproverReviewPanel({ users }) {
  const review = useQuery(() => flows.approverReview(), []);
  const history = useQuery(() => flows.approverChanges(), []);
  const [replacing, setReplacing] = useState(null);
  const [keeping, setKeeping] = useState(null);
  const done = () => {
    setReplacing(null);
    setKeeping(null);
    void review.reload();
    void history.reload();
  };
  return (
    <Stack gap="lg">
      <Group justify="space-between" wrap="wrap">
        <Text size="sm" c="dimmed" maw={640}>
          People named as approvers who have left, are leaving or changed designation. Replace them, or keep them if they should go on
          approving.
        </Text>
        <Button leftSection={<IconReplace size={16} stroke={1.6} />} onClick={() => setReplacing({ from: null })}>
          Replace approver
        </Button>
      </Group>
      <Stack gap="xs">
        <Title order={3} size="h5">
          Approvers to review
        </Title>
        <DataTable
          rows={review.data?.approvers ?? []}
          rowKey={(r) => r.userId}
          caption="Approvers to review"
          loading={review.loading}
          error={review.error}
          onRetry={() => void review.reload()}
          emptyTitle="No approvers to review"
          emptyHint="Named approvers who leave, are leaving or change designation appear here."
          columnsId="approver-review"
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
                    {[r.empCode, r.designation].filter(Boolean).join(' · ')}
                  </Text>
                </div>
              ),
            },
            {
              key: 'reasons',
              header: 'Why',
              render: (r) => (
                <Stack gap={2}>
                  {r.reasons.map((x) => (
                    <Text key={x.kind} size="sm">
                      {reasonText(x)}
                    </Text>
                  ))}
                </Stack>
              ),
            },
            {
              key: 'uses',
              header: 'Named in',
              render: (r) => (
                <div>
                  <Text size="sm">{changeSummary(r.uses)}</Text>
                  {r.where?.length ? (
                    <Text size="xs" c="dimmed">
                      {r.where.join(', ')}
                    </Text>
                  ) : null}
                </div>
              ),
            },
            {
              key: 'actions',
              header: '',
              hideable: false,
              render: (r) => (
                <Group gap="xs" wrap="nowrap" justify="flex-end">
                  <Button size="xs" onClick={() => setReplacing({ from: r.userId })}>
                    Replace
                  </Button>
                  <Button size="xs" variant="default" leftSection={<IconCheck size={14} stroke={1.6} />} onClick={() => setKeeping(r)}>
                    Keep
                  </Button>
                </Group>
              ),
            },
          ]}
        />
      </Stack>
      <Stack gap="xs">
        <Title order={3} size="h5">
          Update history
        </Title>
        <DataTable
          rows={history.data?.changes ?? []}
          rowKey={(r) => r.id}
          caption="Approver update history"
          loading={history.loading}
          error={history.error}
          onRetry={() => void history.reload()}
          emptyTitle="No approver updates yet"
          emptyHint="Each replacement, and each approver kept after a review, is listed here."
          columnsId="approver-changes"
          columns={[
            {
              key: 'at',
              header: 'When',
              render: (r) => (
                <div>
                  <Text size="sm" className="num">
                    {dualDate(nptDateOf(r.at)).bs}
                  </Text>
                  <Text size="xs" c="dimmed" className="num">
                    {fmtTime(r.at)}
                  </Text>
                </div>
              ),
            },
            { key: 'from', header: 'Approver', render: (r) => r.from?.name ?? '—' },
            { key: 'to', header: 'Replaced by', render: (r) => (r.kind === 'kept' ? 'Kept' : (r.to?.name ?? '—')) },
            { key: 'changes', header: 'Changed', render: (r) => (r.kind === 'kept' ? '—' : changeSummary(r.changes)) },
            { key: 'note', header: 'Note', render: (r) => r.note },
            { key: 'by', header: 'By', render: (r) => r.by ?? '—' },
          ]}
        />
      </Stack>
      <ReplaceDialog open={!!replacing} from={replacing?.from ?? null} users={users} onClose={() => setReplacing(null)} onDone={done} />
      <KeepDialog row={keeping} onClose={() => setKeeping(null)} onDone={done} />
    </Stack>
  );
}
