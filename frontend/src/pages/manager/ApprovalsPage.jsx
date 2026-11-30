import { Button, Chip, Group, List, Modal, SegmentedControl, Stack, Text, Textarea, Timeline } from '@mantine/core';
import { IconCheck, IconChecks, IconX } from '@tabler/icons-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { leave as leaveApi, shifts as shiftsApi, workflow as wfApi } from '../../api';
import { people as peopleApi } from '../../api/people';
import { useAuth } from '../../auth/AuthProvider';
import { AllDone } from '../../components/approvals/AllDone';
import { AllRequests } from '../../components/approvals/AllRequests';
import { ApprovalCard } from '../../components/approvals/ApprovalCard';
import { ApprovalTracker } from '../../components/approvals/ApprovalTracker';
import { CardSkeleton } from '../../components/approvals/CardSkeleton';
import { clashSentence, teamClash, teamOf } from '../../components/approvals/clash';
import { ConfirmApprove } from '../../components/approvals/ConfirmApprove';
import { offDayMap, requestDays, spanOf } from '../../components/approvals/days';
import { typeLabel } from '../../components/approvals/describe';
import { stepLabel } from '../../components/approvals/labels';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DelegateApprovals } from '../../components/DelegateApprovals';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/feedback';
import { FormError, FormShell, useFormFeedback } from '../../components/form';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { approveInBatches, inBulk, NOT_IN_BULK } from '../../lib/approvals';
import { TRACKER_FILTERS } from '../../lib/approvalTracker';
import { fmtDateShort, fmtTime, plural } from '../../lib/format';
import { landingPath } from '../../lib/navigation';
import { toast } from '../../lib/toast';
import { useAccess, useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

/** How long a decided card takes to close up before the list reloads (approvals.css .hj-ap-item). */
const LEAVE_MS = 300;
const pause = (ms) => new Promise((resolve) => window.setTimeout(resolve, ms));

/**
 * Approvals: what waits for the viewer's decision. HR and payroll staff can switch to every request of the company
 * (Rigo's request lists, PP-17); HR also to the approval tracker (EV-7), where requests are force-approved, given
 * another approver or cancelled.
 */
export default function ApprovalsPage() {
  const { user, hasRole } = useAuth();
  const roles = user?.roles ?? [];
  const staff = ['owner', 'admin', 'hr', 'payroll_admin'].some((r) => roles.includes(r));
  const isHr = hasRole('hr');
  const [{ view: asked }, setUrl] = useUrlFilters({ view: 'mine' });
  const view = asked === 'tracker' && isHr ? 'tracker' : asked === 'all' && staff ? 'all' : 'mine';
  const setView = (v) => setUrl({ view: v, kind: '', state: '', page: '', ...TRACKER_FILTERS });
  const toggle = staff ? (
    <SegmentedControl
      value={view}
      onChange={setView}
      style={{ alignSelf: 'flex-start' }}
      aria-label="Show"
      data={[
        { value: 'mine', label: 'Waiting for me' },
        { value: 'all', label: 'All requests' },
        ...(isHr ? [{ value: 'tracker', label: 'Tracker' }] : []),
      ]}
    />
  ) : null;
  if (view === 'all')
    return (
      <Stack gap="md">
        <PageHeader title="Approvals" subtitle="Every request in the company, with where it waits and who decided it." />
        {toggle}
        <AllRequests />
      </Stack>
    );
  if (view === 'tracker')
    return (
      <Stack gap="md">
        <PageHeader title="Approvals" subtitle="Every request of every employee, where it waits and who it waits on." />
        {toggle}
        <ApprovalTracker />
      </Stack>
    );
  return <WaitingForMe toggle={toggle} />;
}

function WaitingForMe({ toggle }) {
  const q = useQuery(() => wfApi.inbox(), []);
  const canOpen = useCanOpen();
  const { user } = useAuth();
  const access = useAccess();
  const viewerId = user?.employeeId ?? null;
  const [reject, setReject] = useState(null);
  const [reason, setReason] = useState('');
  // Deciding instead of the step's own approver (HR over a line manager, an admin anywhere) needs a reason.
  const [override, setOverride] = useState(null);
  const [overrideReason, setOverrideReason] = useState('');
  // A swipe right on a phone asks first: the request waits here until it is confirmed.
  const [confirm, setConfirm] = useState(null);
  const [detail, setDetail] = useState(null);
  const [busy, setBusy] = useState(null);
  const [progress, setProgress] = useState(null);
  const [confirmBulk, setConfirmBulk] = useState(false);
  const [outcome, setOutcome] = useState(null);
  // Requests decided a moment ago, closing up before the list reloads; and whether anything was decided here, so the
  // "All done" that follows the last decision takes the keyboard focus its card had.
  const [leaving, setLeaving] = useState(() => new Set());
  const [decided, setDecided] = useState(false);
  // The type filter is in the URL (kind=leave_request), so the Overview and links can open one type directly.
  const [filters, setFilters] = useUrlFilters({ kind: 'all' });
  const kind = filters.kind;
  const items = useMemo(() => q.data?.items ?? [], [q.data]);
  const counts = new Map();
  for (const i of items) counts.set(i.objectType, (counts.get(i.objectType) ?? 0) + 1);
  const kinds = [...counts.keys()].sort((a, b) => counts.get(b) - counts.get(a) || typeLabel(a).localeCompare(typeLabel(b)));
  if (kind !== 'all' && !counts.has(kind)) kinds.push(kind); // keep the chosen filter visible when nothing is left
  const shown = kind === 'all' ? items : items.filter((i) => i.objectType === kind);
  // "Approve all" approves exactly the list on screen, minus the requests that need their own look: terminal commands,
  // exits, terminations and disciplinary decisions, and steps you would decide for someone else (each needs its own reason).
  const bulkable = shown.filter(inBulk);
  const leftOutCommands = shown.filter((i) => i.objectType === 'device_command_request').length;
  const leftOutHr = shown.filter((i) => NOT_IN_BULK.has(i.objectType) && i.objectType !== 'device_command_request').length;
  const leftOutOverrides = shown.filter((i) => !NOT_IN_BULK.has(i.objectType) && i.override).length;
  const leftOut = [
    leftOutCommands ? plural(leftOutCommands, 'terminal command') : null,
    leftOutHr ? plural(leftOutHr, 'exit or disciplinary decision', 'exits or disciplinary decisions') : null,
    leftOutOverrides ? `${plural(leftOutOverrides, 'request')} you would decide for someone else's step` : null,
  ]
    .filter(Boolean)
    .join(' and ');
  const byId = new Map(items.map((i) => [i.instanceId, i]));
  const what = kind === 'all' ? 'requests' : `${typeLabel(kind).toLowerCase()} requests`;

  /*
   * What the cards show beside the request, each optional (a card without it still shows the request): who people
   * are (designation, department, photo and line manager, from the org chart: one call for the whole list), who else
   * in the team is off on the days asked for (the team calendar over every leave request's days), and the company's
   * weekly offs and holidays around those days.
   */
  const org = useQuery(() => peopleApi.orgChart(), [], { enabled: items.length > 0 });
  const leaveSpan = spanOf(items.filter((i) => i.objectType === 'leave_request').map(requestDays), { pad: false });
  const team = useQuery(() => leaveApi.teamCalendar(leaveSpan.from, leaveSpan.to), [leaveSpan?.from, leaveSpan?.to], {
    enabled: !!leaveSpan,
  });
  const calSpan = spanOf(items.map(requestDays));
  const cal = useQuery(() => shiftsApi.calendar(calSpan.from, calSpan.to), [calSpan?.from, calSpan?.to], { enabled: !!calSpan });
  const nodes = org.data?.nodes ?? null;
  const personById = useMemo(() => new Map((nodes ?? []).map((n) => [n.id, n])), [nodes]);
  const offMap = useMemo(() => offDayMap(cal.data?.days), [cal.data]);
  const clashes = useMemo(() => {
    const out = new Map();
    if (!team.data) return out;
    for (const it of items) {
      const days = it.objectType === 'leave_request' ? requestDays(it) : null;
      const requesterId = it.employee?.id;
      if (!days || !requesterId) continue;
      // The team calendar of HR is the whole company: keep to the requester's team when the org chart says who that is.
      const inTeam = nodes ? teamOf(nodes, requesterId) : null;
      const c = teamClash(team.data.days, { requesterId, from: days.from, to: days.to, inTeam });
      if (!c.people.length) continue;
      const managerId = personById.get(requesterId)?.manager_id;
      const word = !inTeam ? null : managerId && managerId === viewerId ? 'your' : 'their';
      out.set(it.instanceId, { ...c, sentence: clashSentence(c, { team: word }) });
    }
    return out;
  }, [items, team.data, nodes, personById, viewerId]);
  const home = landingPath(access);

  const rejectFb = useFormFeedback();
  const overrideFb = useFormFeedback();

  /*
   * The queue by keyboard (UX-016: reaching Approve on the first request took 33 key presses). The list is one Tab
   * stop; on a request, J or ArrowDown and K or ArrowUp move, A approves (asking for a reason where one is needed), R
   * opens the Reject dialog, which asks for a reason before anything is sent, and Enter opens the details. Keys only act
   * while a request itself has focus, never while typing. After a decision, focus moves to the next request.
   */
  const listRef = useRef(null);
  const [active, setActive] = useState(0);
  const refocus = useRef(false);
  const current = Math.min(active, Math.max(0, shown.length - 1));
  const focusCard = (i) => listRef.current?.querySelectorAll('[data-approval]')[i]?.focus();
  useEffect(() => {
    if (!refocus.current || !shown.length) return;
    refocus.current = false;
    focusCard(current);
  }, [shown.length, current]);

  /** After a decision the card closes up, then the inbox reloads. Focus on that card moves on to the next request. */
  const settle = async (it) => {
    const card = listRef.current?.querySelector(`[data-id="${CSS.escape(String(it.instanceId))}"]`);
    if (card?.contains(document.activeElement)) refocus.current = true;
    setDecided(true);
    setLeaving((s) => new Set(s).add(it.instanceId));
    await pause(LEAVE_MS);
    try {
      await q.reload();
    } finally {
      setLeaving((s) => {
        const next = new Set(s);
        next.delete(it.instanceId);
        return next;
      });
    }
  };
  /** Approves; a failure is thrown to the caller (the override dialog shows it in the form). */
  const approveNow = async (it, why) => {
    setBusy(it.instanceId);
    try {
      await wfApi.approve(it.instanceId, why ? { reason: why } : undefined);
      toast.ok('Approved.');
      setOverride(null);
      setConfirm(null);
    } finally {
      setBusy(null);
    }
    await settle(it);
  };
  const approve = async (it) => {
    if (it.override) {
      setOverrideReason('');
      overrideFb.reset();
      setOverride(it);
      return;
    }
    try {
      await approveNow(it);
    } catch (e) {
      toast.err(e);
    }
  };
  const openReject = (it) => {
    rejectFb.reset();
    setReject(it);
  };
  const doReject = async () => {
    if (!reject) return;
    const it = reject;
    setBusy(it.instanceId);
    try {
      await wfApi.reject(it.instanceId, reason);
      toast.ok('Rejected.');
      setReject(null);
      setReason('');
    } finally {
      setBusy(null);
    }
    await settle(it);
  };
  const atLeast3 = (text) => (text.trim().length >= 3 ? null : 'Give a reason of at least 3 characters');
  const bulk = async () => {
    const ids = bulkable.map((i) => i.instanceId);
    setBusy('bulk');
    setProgress({ done: 0, total: ids.length });
    try {
      const r = await approveInBatches(ids, (batch) => wfApi.bulkApprove(batch), {
        onProgress: (done, total) => setProgress({ done, total }),
      });
      if (!r.failed.length && !r.notTried.length) toast.ok(`${plural(r.approved.length, 'request')} approved.`);
      else setOutcome(r);
      setDecided(true);
      await q.reload();
    } finally {
      setBusy(null);
      setProgress(null);
    }
  };
  const nameOf = (id) => {
    const it = byId.get(id);
    return it ? `${it.employee?.nameEn ?? 'Unknown employee'}, ${typeLabel(it.objectType).toLowerCase()}` : 'A request';
  };
  const openDetail = async (it) => {
    try {
      setDetail(await wfApi.detail(it.instanceId));
    } catch (e) {
      toast.err(e);
    }
  };
  /** A swipe on a phone only asks: right opens the confirm sheet (or the override's reason), left the Reject dialog. */
  const onSwipe = (it, idx) => (decision) => {
    if (busy || leaving.has(it.instanceId)) return;
    setActive(idx);
    if (decision === 'reject') openReject(it);
    else if (it.override) void approve(it);
    else setConfirm(it);
  };

  const onCardKey = (e, it, idx) => {
    if (e.target !== e.currentTarget || e.altKey || e.ctrlKey || e.metaKey) return;
    const move = (i) => {
      e.preventDefault();
      setActive(i);
      focusCard(i);
    };
    const k = e.key;
    if (k === 'j' || k === 'ArrowDown') move(Math.min(idx + 1, shown.length - 1));
    else if (k === 'k' || k === 'ArrowUp') move(Math.max(idx - 1, 0));
    else if (k === 'Home') move(0);
    else if (k === 'End') move(shown.length - 1);
    else if (k === 'a' || k === 'r' || k === 'Enter') {
      e.preventDefault();
      if (busy || leaving.has(it.instanceId)) return;
      if (k === 'Enter') void openDetail(it);
      else if (k === 'r') {
        refocus.current = true;
        openReject(it);
      } else {
        refocus.current = true;
        void approve(it);
      }
    }
  };

  return (
    <Stack gap="md">
      <PageHeader
        title="Approvals"
        subtitle={
          items.length
            ? `${items.length} ${items.length === 1 ? 'request is' : 'requests are'} waiting for your decision.`
            : 'Leave, attendance, overtime, expense and other requests that need your decision.'
        }
        actions={
          <>
            <DelegateApprovals />
            {bulkable.length > 1 ? (
              <Button
                variant="default"
                leftSection={<IconChecks size={16} stroke={1.6} />}
                loading={busy === 'bulk'}
                onClick={() => setConfirmBulk(true)}
              >
                Approve all ({bulkable.length})
              </Button>
            ) : null}
          </>
        }
      />
      {toggle}

      {kinds.length > 1 || kind !== 'all' ? (
        <Chip.Group multiple={false} value={kind} onChange={(v) => setFilters({ kind: v })}>
          <Group gap="xs" wrap="wrap" role="radiogroup" aria-label="Show requests of one type">
            <Chip value="all">
              <span className="hj-chip">
                All <span className="hj-count num">{items.length}</span>
              </span>
            </Chip>
            {kinds.map((k) => (
              <Chip key={k} value={k}>
                <span className="hj-chip">
                  {typeLabel(k)} <span className="hj-count num">{counts.get(k) ?? 0}</span>
                </span>
              </Chip>
            ))}
          </Group>
        </Chip.Group>
      ) : null}

      {progress ? (
        <Text size="sm" c="dimmed" className="num" role="status">
          Approving {progress.done} of {progress.total}…
        </Text>
      ) : null}

      {q.error ? <ErrorState error={q.error} title="The inbox could not be loaded" onRetry={() => void q.reload()} /> : null}
      {q.loading && items.length === 0 && !q.error ? <CardSkeleton /> : null}
      {!q.loading && !q.error && items.length === 0 ? <AllDone home={home === '/approvals' ? null : home} focus={decided} /> : null}
      {!q.loading && !q.error && items.length > 0 && shown.length === 0 ? (
        <EmptyState
          title={`No ${what} are waiting for you`}
          hint="Show every type to see the rest."
          action={{ label: 'Show all requests', onClick: () => setFilters({ kind: 'all' }) }}
        />
      ) : null}

      {shown.length ? (
        <div>
          <p className="hj-ap-hint" data-for="keys" id="approvals-keys">
            Keyboard: on a request, <kbd>J</kbd> and <kbd>K</kbd> move, <kbd>A</kbd> approves, <kbd>R</kbd> rejects and <kbd>Enter</kbd>{' '}
            opens the details.
          </p>
          <p className="hj-ap-hint" data-for="touch">
            Swipe a request right to approve or left to reject; you confirm each one.
          </p>
        </div>
      ) : null}
      {shown.length ? (
        <div className="hj-ap-list" ref={listRef} role="list" aria-label={`Requests waiting for you, ${shown.length}`}>
          {shown.map((it, idx) => {
            const profile = it.employee ? `/employees/${it.employee.id}` : null;
            return (
              <ApprovalCard
                key={it.instanceId}
                item={it}
                tabbable={idx === current}
                busy={busy}
                leaving={leaving.has(it.instanceId)}
                person={it.employee ? personById.get(it.employee.id) : null}
                days={requestDays(it)}
                offMap={offMap}
                clash={clashes.get(it.instanceId) ?? null}
                // Without the team calendar, the server's own list of colleagues off on those days stands in.
                alsoOff={team.error ? it.summary?.teamOverlap : null}
                viewerId={viewerId}
                profileHref={profile && canOpen(profile) ? profile : null}
                onFocus={() => setActive(idx)}
                onKeyDown={(e) => onCardKey(e, it, idx)}
                onApprove={() => approve(it)}
                onReject={() => openReject(it)}
                onDetails={() => void openDetail(it)}
                onSwipe={onSwipe(it, idx)}
              />
            );
          })}
        </div>
      ) : null}

      <ConfirmApprove
        item={confirm}
        person={confirm?.employee ? personById.get(confirm.employee.id) : null}
        busy={!!confirm && busy === confirm.instanceId}
        onClose={() => setConfirm(null)}
        onConfirm={async () => {
          try {
            await approveNow(confirm);
          } catch (e) {
            toast.err(e);
          }
        }}
      />

      <Modal opened={!!reject} onClose={() => setReject(null)} title="Reject request" centered>
        <FormShell
          feedback={rejectFb}
          validate={() => ({ reason: atLeast3(reason) })}
          onSubmit={doReject}
          gap="sm"
          aria-label="Reject request"
        >
          {reject ? (
            <Text size="sm" c="dimmed">
              {reject.employee?.nameEn ?? 'This employee'} will see your reason.
            </Text>
          ) : null}
          <Textarea
            label="Reason"
            description="At least 3 characters."
            value={reason}
            onChange={(e) => {
              setReason(e.currentTarget.value);
              rejectFb.clear('reason');
            }}
            error={rejectFb.errors.reason}
            autosize
            minRows={2}
            required
            data-autofocus
          />
          <FormError feedback={rejectFb} title="Not rejected" />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setReject(null)}>
              Cancel
            </Button>
            <Button
              type="submit"
              color="red"
              leftSection={<IconX size={16} stroke={1.6} />}
              loading={!!reject && busy === reject.instanceId}
            >
              Reject request
            </Button>
          </Group>
        </FormShell>
      </Modal>

      <Modal opened={!!override} onClose={() => setOverride(null)} title="Approve instead of the approver" centered>
        <FormShell
          feedback={overrideFb}
          validate={() => ({ reason: atLeast3(overrideReason) })}
          onSubmit={() => approveNow(override, overrideReason.trim())}
          gap="sm"
          aria-label="Approve instead of the approver"
        >
          <Text size="sm" c="dimmed">
            This step belongs to {override?.stepLabel ?? 'someone else'}. Approving it for them is recorded as an override with your reason.
          </Text>
          <Textarea
            label="Reason"
            description="At least 3 characters."
            value={overrideReason}
            onChange={(e) => {
              setOverrideReason(e.currentTarget.value);
              overrideFb.clear('reason');
            }}
            error={overrideFb.errors.reason}
            autosize
            minRows={2}
            required
            data-autofocus
          />
          <FormError feedback={overrideFb} title="Not approved" />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setOverride(null)}>
              Cancel
            </Button>
            <Button type="submit" leftSection={<IconCheck size={16} stroke={1.6} />} loading={!!override && busy === override.instanceId}>
              Approve
            </Button>
          </Group>
        </FormShell>
      </Modal>

      <ConfirmDialog
        opened={confirmBulk}
        onClose={() => setConfirmBulk(false)}
        color="brand"
        title={`Approve ${plural(bulkable.length, kind === 'all' ? 'request' : `${typeLabel(kind).toLowerCase()} request`)}?`}
        confirmLabel={`Approve ${bulkable.length}`}
        message={`Every ${kind === 'all' ? 'request' : `${typeLabel(kind).toLowerCase()} request`} in the list is approved in one go${
          leftOut ? `, except ${leftOut}, which you open one at a time` : ''
        }. Reject any that need it first.`}
        onConfirm={bulk}
      />

      <Modal opened={!!outcome} onClose={() => setOutcome(null)} title="Not every request was approved" centered>
        {outcome ? (
          <Stack gap="sm">
            <Text size="sm">
              {plural(outcome.approved.length, 'request')} approved.
              {outcome.failed.length ? ` ${plural(outcome.failed.length, 'request')} could not be approved:` : ''}
            </Text>
            {outcome.failed.length ? (
              <List size="sm" spacing={4}>
                {outcome.failed.slice(0, 20).map((f) => (
                  <List.Item key={f.id}>
                    {nameOf(f.id)}: {f.error}
                  </List.Item>
                ))}
                {outcome.failed.length > 20 ? <List.Item>and {outcome.failed.length - 20} more</List.Item> : null}
              </List>
            ) : null}
            {outcome.notTried.length ? (
              <Text size="sm" c="red">
                {plural(outcome.notTried.length, 'request')} were not sent because the connection failed
                {outcome.error?.message ? ` (${outcome.error.message})` : ''}. They are still in your list; try again.
              </Text>
            ) : null}
            <Group justify="flex-end">
              <Button onClick={() => setOutcome(null)}>Close</Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>

      <Modal opened={!!detail} onClose={() => setDetail(null)} title="Approval history" centered>
        {detail ? (
          <Stack>
            <Group gap="xs" wrap="nowrap" align="flex-start">
              <Text size="sm" c="dimmed" style={{ flex: 'none' }}>
                Approval chain:
              </Text>
              <Text size="sm">{detail.instance.steps.map(stepLabel).join(', then ')}</Text>
            </Group>
            <Group gap="xs">
              <Text size="sm" c="dimmed">
                State:
              </Text>
              <StatusBadge status={detail.instance.state} />
            </Group>
            <Timeline bulletSize={16} lineWidth={2} active={detail.actions.length} mt="xs">
              <Timeline.Item title="Submitted">
                <Text size="xs" c="dimmed">
                  {fmtDateShort(detail.instance.created_at)} at {fmtTime(detail.instance.created_at)}
                </Text>
              </Timeline.Item>
              {detail.actions.map((a, i) => (
                <Timeline.Item key={i} title={`${a.decision.charAt(0).toUpperCase() + a.decision.slice(1)} by ${a.actor_name}`}>
                  <Text size="xs" c="dimmed">
                    {fmtDateShort(a.acted_at)} at {fmtTime(a.acted_at)}
                  </Text>
                  {a.reason ? <Text size="xs">“{a.reason}”</Text> : null}
                  <Text size="xs" c="dimmed" ff="monospace">
                    Signature {a.signature.slice(0, 16)}…
                  </Text>
                </Timeline.Item>
              ))}
            </Timeline>
          </Stack>
        ) : null}
      </Modal>
    </Stack>
  );
}

/**
 * Approvals: what waits for you and, for HR and administrators, the Tracker (EV-7, RigoHR's Approval Tracker) with
 * every request of every employee by state. Managers see only their own inbox.
 */
