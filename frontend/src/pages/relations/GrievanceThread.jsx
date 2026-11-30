import {
  Alert,
  Anchor,
  Button,
  Checkbox,
  Divider,
  Group,
  MultiSelect,
  Paper,
  Select,
  Stack,
  Text,
  Textarea,
  TextInput,
  UnstyledButton,
} from '@mantine/core';
import { IconLock, IconPaperclip } from '@tabler/icons-react';
import { useState } from 'react';
import { auth as authApi } from '../../api';
import { GRIEVANCE_STATUS_LABEL, OUTCOME_LABEL, relations } from '../../api/relations';
import { useAuth } from '../../auth/AuthProvider';
import { DateField } from '../../components/BsDatePicker';
import { ErrorState, LoadingState } from '../../components/feedback';
import { CategoryBadge, StatusPill } from '../../components/StatusBadge';
import { fmtAd, fmtDateLong, fmtTime, nptInstant, relativeTime, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const STATUS_TONE = {
  submitted: 'info',
  under_review: 'info',
  hearing_scheduled: 'info',
  decided: 'success',
  appealed: 'warning',
  closed: 'neutral',
  withdrawn: 'neutral',
};

export function GrievanceStatusBadge({ status }) {
  return <StatusPill tone={STATUS_TONE[status]}>{GRIEVANCE_STATUS_LABEL[status] ?? status}</StatusPill>;
}

const OUTCOMES = Object.keys(OUTCOME_LABEL).map((v) => ({ value: v, label: OUTCOME_LABEL[v] }));
const OPEN = ['submitted', 'under_review', 'hearing_scheduled'];

/** One grievance: the account, the conversation and, for the committee and HR, the hearing, decision and appeal steps. */
export function GrievanceThread({ id, onChanged }) {
  const { hasRole } = useAuth();
  const q = useQuery(() => relations.grievance(id), [id]);
  const [note, setNote] = useState('');
  const [shared, setShared] = useState(false);
  const [actionDate, setActionDate] = useState(null);
  const [editing, setEditing] = useState(null);
  const [reopening, setReopening] = useState(null);
  const types = useQuery(() => relations.grievanceCategories(), []);
  const [hearing, setHearing] = useState(null);
  const [decision, setDecision] = useState(null);
  const [appeal, setAppeal] = useState(null);
  const [appealDecision, setAppealDecision] = useState(null);
  const [busy, setBusy] = useState(false);
  const isHr = hasRole('hr');
  const users = useQuery(() => authApi.users(), [], { enabled: isHr });

  if (q.error) return <ErrorState title="Could not open this grievance" error={q.error} onRetry={() => void q.reload()} />;
  if (!q.data) return <LoadingState label="Opening the grievance" lines={4} />;
  const { grievance: g, notes, files, canAppeal, appealUntil, canReopen } = q.data;
  const typeOptions = (types.data?.categories ?? []).map((c) => ({ value: c.code, label: c.nameEn }));
  if (!typeOptions.some((o) => o.value === g.category)) typeOptions.push({ value: g.category, label: g.categoryName });
  const handler = g.role !== 'complainant';
  const done = async (fn, msg) => {
    setBusy(true);
    try {
      await fn();
      toast.ok(msg);
      await q.reload();
      onChanged?.();
      return true;
    } catch (e) {
      toast.err(e);
      return false;
    } finally {
      setBusy(false);
    }
  };

  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <div style={{ minWidth: 0 }}>
          <Text size="xs" c="dimmed" ff="monospace">
            G-{g.number}
          </Text>
          <Text fw={600}>{g.subject}</Text>
          <Text size="xs" c="dimmed">
            {g.categoryName}, filed {fmtDateLong(g.createdAt.slice(0, 10))}
            {handler && g.employeeName ? ` by ${g.employeeName}${g.empCode ? ` (${g.empCode})` : ''}` : ''}
            {!handler && g.anonymous ? ', anonymously' : ''}
          </Text>
          {g.incidentDate || g.repeated ? (
            <Text size="xs" c="dimmed">
              {g.incidentDate ? `Incident on ${fmtDateLong(g.incidentDate)}` : 'Incident'}
              {g.repeated ? ', repeated' : ''}
            </Text>
          ) : null}
        </div>
        <GrievanceStatusBadge status={g.status} />
      </Group>
      <Alert variant="light" color="grape" icon={<IconLock size={16} stroke={1.6} />}>
        {handler
          ? 'Confidential. Only HR and the grievance committee can see this, and each time you open it is recorded.'
          : 'Confidential. Only HR and the grievance committee can see this. Your manager is never shown it.'}
      </Alert>
      <Paper withBorder p="sm">
        <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
          {g.description}
        </Text>
        {g.concerns ? (
          <Text size="xs" c="dimmed" mt="xs">
            Concerns: {g.concerns}
          </Text>
        ) : null}
        {files.length ? (
          <Group gap="xs" mt="sm">
            {files.map((f) => (
              <Anchor key={f.id} size="xs" href={relations.grievanceFileUrl(g.id, f.id)} target="_blank" rel="noopener">
                <IconPaperclip size={12} /> {f.filename}
              </Anchor>
            ))}
          </Group>
        ) : null}
      </Paper>

      {g.hearingAt ? (
        <Text size="sm">
          Hearing: <b>{fmtAd(g.hearingAt.slice(0, 10))}</b> at {fmtTime(g.hearingAt)}
          {g.hearingPlace ? `, ${g.hearingPlace}` : ''}
        </Text>
      ) : null}
      {g.outcome ? (
        <Paper withBorder p="sm" bg="var(--mantine-color-default-hover)">
          <Group gap="xs" mb={4}>
            <Text size="sm" fw={600}>
              Decision
            </Text>
            <CategoryBadge>{OUTCOME_LABEL[g.outcome] ?? g.outcome}</CategoryBadge>
            {g.decidedAt ? (
              <Text size="xs" c="dimmed">
                {relativeTime(g.decidedAt)}
              </Text>
            ) : null}
          </Group>
          <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
            {g.findings}
          </Text>
        </Paper>
      ) : null}
      {g.appealReason ? (
        <Paper withBorder p="sm">
          <Text size="sm" fw={600}>
            Appeal
          </Text>
          <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
            {g.appealReason}
          </Text>
        </Paper>
      ) : null}
      {g.appealNote ? (
        <Paper withBorder p="sm">
          <Text size="sm" fw={600}>
            Appeal decision: {g.appealOutcome === 'decision_upheld' ? 'original decision stands' : 'decision changed'}
          </Text>
          <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
            {g.appealNote}
          </Text>
        </Paper>
      ) : null}

      <Divider label="Messages" labelPosition="left" />
      {notes.length ? (
        <Stack gap="xs">
          {notes.map((n) => (
            <Paper key={n.id} withBorder p="xs" style={n.shared ? undefined : { borderStyle: 'dashed' }}>
              <Group justify="space-between">
                <Text size="xs" fw={600}>
                  {n.mine ? 'You' : n.fromComplainant ? (g.anonymous ? 'Not disclosed' : 'Employee') : n.authorName}
                </Text>
                <Group gap={6}>
                  {!n.shared ? <CategoryBadge size="xs">Committee only</CategoryBadge> : null}
                  <Text size="xs" c="dimmed">
                    {n.actionDate ? `Action date ${fmtAd(n.actionDate)}` : relativeTime(n.createdAt)}
                    {n.editedAt ? ', edited' : ''}
                  </Text>
                </Group>
              </Group>
              {editing?.id === n.id ? (
                <Stack gap={6} mt={4}>
                  <Textarea
                    aria-label="Note"
                    value={editing.body}
                    onChange={(e) => setEditing({ ...editing, body: e.currentTarget.value })}
                    autosize
                    minRows={2}
                    maxLength={4000}
                  />
                  {handler ? (
                    <Group gap="sm" align="flex-end">
                      <DateField
                        label="Action date"
                        size="xs"
                        value={editing.actionDate}
                        onChange={(v) => setEditing({ ...editing, actionDate: v })}
                        maxDate={todayNpt()}
                        clearable
                      />
                      <Checkbox
                        label="Notify the employee"
                        checked={editing.shared}
                        onChange={(e) => setEditing({ ...editing, shared: e.currentTarget.checked })}
                      />
                    </Group>
                  ) : null}
                  <Group justify="flex-end" gap="xs">
                    <Button size="xs" variant="default" onClick={() => setEditing(null)}>
                      Cancel
                    </Button>
                    <Button
                      size="xs"
                      loading={busy}
                      disabled={!editing.body.trim()}
                      onClick={async () => {
                        const b = { body: editing.body.trim() };
                        if (handler) Object.assign(b, { actionDate: editing.actionDate, shared: editing.shared });
                        if (await done(() => relations.editNote(g.id, n.id, b), 'Saved.')) setEditing(null);
                      }}
                    >
                      Save
                    </Button>
                  </Group>
                </Stack>
              ) : (
                <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
                  {n.body}
                </Text>
              )}
              {n.canEdit && editing?.id !== n.id ? (
                <Group gap="sm" mt={4}>
                  <UnstyledButton
                    fz="xs"
                    c="dimmed"
                    onClick={() => setEditing({ id: n.id, body: n.body, actionDate: n.actionDate, shared: n.shared })}
                  >
                    Edit
                  </UnstyledButton>
                  <UnstyledButton
                    fz="xs"
                    c="dimmed"
                    onClick={() => {
                      if (window.confirm('Remove this note?')) void done(() => relations.deleteNote(g.id, n.id), 'Removed.');
                    }}
                  >
                    Remove
                  </UnstyledButton>
                </Group>
              ) : null}
            </Paper>
          ))}
        </Stack>
      ) : (
        <Text size="sm" c="dimmed">
          No messages yet.
        </Text>
      )}
      {!['closed', 'withdrawn'].includes(g.status) ? (
        <Stack gap="xs">
          <Textarea
            placeholder={handler ? 'Add a note' : 'Send a message to the committee'}
            value={note}
            onChange={(e) => setNote(e.currentTarget.value)}
            autosize
            minRows={2}
            maxLength={4000}
          />
          <Group justify="space-between" align="flex-end">
            {handler ? (
              <Group gap="sm" align="flex-end">
                <DateField label="Action date" size="xs" value={actionDate} onChange={setActionDate} maxDate={todayNpt()} clearable />
                <Checkbox label="Notify the employee" checked={shared} onChange={(e) => setShared(e.currentTarget.checked)} />
              </Group>
            ) : (
              <span />
            )}
            <Button
              size="xs"
              loading={busy}
              disabled={!note.trim()}
              onClick={async () => {
                if (await done(() => relations.addNote(g.id, note.trim(), shared, handler ? actionDate : null), 'Sent.')) {
                  setNote('');
                  setShared(false);
                  setActionDate(null);
                }
              }}
            >
              Send
            </Button>
          </Group>
        </Stack>
      ) : null}

      {handler && OPEN.includes(g.status) ? (
        <>
          <Divider label="Committee actions" labelPosition="left" />
          <Select
            label="Grievance type"
            size="xs"
            maw={280}
            data={typeOptions}
            value={g.category}
            allowDeselect={false}
            disabled={busy}
            onChange={(v) => {
              if (v && v !== g.category) void done(() => relations.updateGrievance(g.id, { category: v }), 'Grievance type changed.');
            }}
          />
          <Group gap="xs">
            {g.status === 'submitted' ? (
              <Button
                size="xs"
                variant="default"
                loading={busy}
                onClick={() => done(() => relations.updateGrievance(g.id, { status: 'under_review' }), 'Marked as under review.')}
              >
                Start review
              </Button>
            ) : null}
            <Button
              size="xs"
              variant="default"
              onClick={() => setHearing({ date: g.hearingAt?.slice(0, 10) ?? null, time: '10:00', place: g.hearingPlace ?? '' })}
            >
              {g.hearingAt ? 'Change hearing' : 'Schedule hearing'}
            </Button>
            <Button size="xs" onClick={() => setDecision({ outcome: null, findings: '' })}>
              Record decision
            </Button>
          </Group>
          {hearing ? (
            <Paper withBorder p="sm">
              <Stack gap="xs">
                <Group grow>
                  <DateField
                    label="Date"
                    value={hearing.date}
                    onChange={(v) => setHearing({ ...hearing, date: v })}
                    minDate={todayNpt()}
                    required
                  />
                  <TextInput
                    label="Time"
                    type="time"
                    value={hearing.time}
                    onChange={(e) => setHearing({ ...hearing, time: e.currentTarget.value })}
                  />
                </Group>
                <TextInput
                  label="Place or link"
                  value={hearing.place}
                  onChange={(e) => setHearing({ ...hearing, place: e.currentTarget.value })}
                  maxLength={200}
                />
                <Group justify="flex-end">
                  <Button size="xs" variant="default" onClick={() => setHearing(null)}>
                    Cancel
                  </Button>
                  <Button
                    size="xs"
                    loading={busy}
                    disabled={!hearing.date || !hearing.time}
                    onClick={async () => {
                      if (
                        await done(
                          () =>
                            relations.updateGrievance(g.id, {
                              hearingAt: nptInstant(hearing.date, hearing.time),
                              hearingPlace: hearing.place.trim() || null,
                            }),
                          'Hearing set. The employee was told.',
                        )
                      )
                        setHearing(null);
                    }}
                  >
                    Save
                  </Button>
                </Group>
              </Stack>
            </Paper>
          ) : null}
          {decision ? (
            <Paper withBorder p="sm">
              <Stack gap="xs">
                <Select
                  label="Outcome"
                  data={OUTCOMES}
                  value={decision.outcome}
                  onChange={(v) => setDecision({ ...decision, outcome: v })}
                  allowDeselect={false}
                />
                <Textarea
                  label="Findings and what will happen"
                  description="The employee reads this."
                  value={decision.findings}
                  onChange={(e) => setDecision({ ...decision, findings: e.currentTarget.value })}
                  autosize
                  minRows={3}
                  maxLength={8000}
                />
                <Group justify="flex-end">
                  <Button size="xs" variant="default" onClick={() => setDecision(null)}>
                    Cancel
                  </Button>
                  <Button
                    size="xs"
                    loading={busy}
                    disabled={!decision.outcome || !decision.findings.trim()}
                    onClick={async () => {
                      if (
                        await done(
                          () => relations.decide(g.id, { outcome: decision.outcome, findings: decision.findings.trim() }),
                          'Decision recorded.',
                        )
                      )
                        setDecision(null);
                    }}
                  >
                    Record decision
                  </Button>
                </Group>
              </Stack>
            </Paper>
          ) : null}
          {isHr ? (
            <MultiSelect
              label="Exclude from this case"
              description="People with a conflict of interest lose access to it."
              size="xs"
              searchable
              clearable
              data={(users.data?.users ?? []).filter((u) => u.status === 'active').map((u) => ({ value: u.id, label: u.name }))}
              value={g.excludedUserIds}
              onChange={(v) => {
                void done(() => relations.updateGrievance(g.id, { excludeUserIds: v }), 'Saved.');
              }}
            />
          ) : null}
        </>
      ) : null}

      {g.role === 'hr' && g.status === 'appealed' ? (
        appealDecision ? (
          <Paper withBorder p="sm">
            <Stack gap="xs">
              <Select
                label="Appeal outcome"
                value={appealDecision.outcome}
                allowDeselect={false}
                onChange={(v) => setAppealDecision({ ...appealDecision, outcome: v })}
                data={[
                  { value: 'decision_upheld', label: 'The original decision stands' },
                  { value: 'decision_changed', label: 'Change the decision' },
                ]}
              />
              {appealDecision.outcome === 'decision_changed' ? (
                <Select
                  label="New outcome"
                  data={OUTCOMES}
                  value={appealDecision.newOutcome}
                  onChange={(v) => setAppealDecision({ ...appealDecision, newOutcome: v })}
                />
              ) : null}
              <Textarea
                label="Reasons"
                value={appealDecision.note}
                onChange={(e) => setAppealDecision({ ...appealDecision, note: e.currentTarget.value })}
                autosize
                minRows={3}
              />
              <Group justify="flex-end">
                <Button size="xs" variant="default" onClick={() => setAppealDecision(null)}>
                  Cancel
                </Button>
                <Button
                  size="xs"
                  loading={busy}
                  disabled={!appealDecision.note.trim() || (appealDecision.outcome === 'decision_changed' && !appealDecision.newOutcome)}
                  onClick={async () => {
                    if (
                      await done(
                        () =>
                          relations.decideAppeal(g.id, {
                            outcome: appealDecision.outcome,
                            note: appealDecision.note.trim(),
                            ...(appealDecision.newOutcome ? { newOutcome: appealDecision.newOutcome } : {}),
                          }),
                        'Appeal decided.',
                      )
                    )
                      setAppealDecision(null);
                  }}
                >
                  Decide appeal
                </Button>
              </Group>
            </Stack>
          </Paper>
        ) : (
          <Button size="xs" onClick={() => setAppealDecision({ outcome: 'decision_upheld', newOutcome: null, note: '' })}>
            Hear the appeal
          </Button>
        )
      ) : null}

      {g.role === 'complainant' ? (
        <Group gap="xs">
          {OPEN.includes(g.status) ? (
            <Button
              size="xs"
              variant="subtle"
              color="gray"
              loading={busy}
              onClick={() => done(() => relations.withdraw(g.id), 'Grievance withdrawn.')}
            >
              Withdraw
            </Button>
          ) : null}
          {canAppeal && appeal === null ? (
            <Button size="xs" variant="default" onClick={() => setAppeal('')}>
              Appeal{appealUntil ? ` (until ${fmtAd(appealUntil.slice(0, 10))})` : ''}
            </Button>
          ) : null}
          {g.status === 'decided' ? (
            <Button size="xs" variant="subtle" loading={busy} onClick={() => done(() => relations.close(g.id), 'Grievance closed.')}>
              Accept and close
            </Button>
          ) : null}
        </Group>
      ) : null}
      {g.role === 'hr' && g.status === 'decided' ? (
        <Group>
          <Button
            size="xs"
            variant="subtle"
            color="gray"
            loading={busy}
            onClick={() => done(() => relations.close(g.id), 'Grievance closed.')}
          >
            Close
          </Button>
        </Group>
      ) : null}
      {canReopen ? (
        reopening === null ? (
          <Group>
            <Button size="xs" variant="default" onClick={() => setReopening('')}>
              Revert to unresolved
            </Button>
          </Group>
        ) : (
          <Paper withBorder p="sm">
            <Stack gap="xs">
              <Textarea
                label="Why is it being reopened?"
                description="The employee sees this and is told the case is under review again."
                value={reopening}
                onChange={(e) => setReopening(e.currentTarget.value)}
                autosize
                minRows={2}
                maxLength={1000}
              />
              <Group justify="flex-end">
                <Button size="xs" variant="default" onClick={() => setReopening(null)}>
                  Cancel
                </Button>
                <Button
                  size="xs"
                  loading={busy}
                  disabled={!reopening.trim()}
                  onClick={async () => {
                    if (await done(() => relations.reopen(g.id, reopening.trim()), 'Reopened for review.')) setReopening(null);
                  }}
                >
                  Reopen
                </Button>
              </Group>
            </Stack>
          </Paper>
        )
      ) : null}
      {appeal !== null ? (
        <Paper withBorder p="sm">
          <Stack gap="xs">
            <Textarea
              label="Why do you disagree with the decision?"
              value={appeal}
              onChange={(e) => setAppeal(e.currentTarget.value)}
              autosize
              minRows={3}
              maxLength={4000}
            />
            <Text size="xs" c="dimmed">
              HR hears appeals. You can appeal only once.
            </Text>
            <Group justify="flex-end">
              <Button size="xs" variant="default" onClick={() => setAppeal(null)}>
                Cancel
              </Button>
              <Button
                size="xs"
                loading={busy}
                disabled={!appeal.trim()}
                onClick={async () => {
                  if (await done(() => relations.appeal(g.id, appeal.trim()), 'Appeal sent to HR.')) setAppeal(null);
                }}
              >
                Send appeal
              </Button>
            </Group>
          </Stack>
        </Paper>
      ) : null}
    </Stack>
  );
}
