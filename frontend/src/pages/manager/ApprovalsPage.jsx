import { Anchor, Badge, Button, Chip, Divider, Group, List, Modal, Paper, Stack, Text, Textarea, Timeline } from '@mantine/core';
import { IconCheck, IconChecks, IconCircleCheck, IconUserShield, IconX } from '@tabler/icons-react';
import { Fragment, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { leave as leaveApi, workflow as wfApi } from '../../api';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { EmptyState } from '../../components/EmptyState';
import { DelegateApprovals } from '../../components/DelegateApprovals';
import { ErrorState, LoadingState } from '../../components/feedback';
import { FormError, FormShell, useFormFeedback } from '../../components/form';
import { NepaliName } from '../../components/NepaliName';
import { PageHeader } from '../../components/PageHeader';
import { approveInBatches, HR_ACTION_LABEL, humanize, inBulk, isHrAction, NOT_IN_BULK, summaryFields } from '../../lib/approvals';
import { bsMonthLabel, fmtDateShort, fmtMoney, fmtTime, minutesToHm, plural, relativeTime } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { EXPENSE_TYPE_LABEL, expenseSummary } from '../expenses/approvalSummary';
import { ProfileChangeSummary } from '../../components/people/ProfileChangeSummary';
import { PersonAvatar } from '../../components/people/PersonAvatar';

const TYPE_LABEL = {
  leave_request: 'Leave',
  regularisation_request: 'Attendance correction',
  ot_request: 'Overtime',
  payroll_run: 'Payroll run',
  timesheet: 'Timesheet',
  shift_swap: 'Shift swap',
  letter_request: 'Letter request',
  probation_review: 'Probation',
  resignation: 'Resignation',
  job_requisition: 'Hiring request',
  job_offer: 'Job offer',
  profile_change: 'Profile change',
  training_nomination: 'Training',
  tax_declaration: 'Tax savings',
  device_command_request: 'Terminal command',
  attendance_change_request: 'Attendance change',
  ...HR_ACTION_LABEL,
  ...EXPENSE_TYPE_LABEL,
};

const typeLabel = (k) => TYPE_LABEL[k] ?? humanize(k);

function dateRange(from, to) {
  const f = String(from);
  const t = String(to);
  return t && t !== 'undefined' && t !== f ? `${fmtDateShort(f)} to ${fmtDateShort(t)}` : fmtDateShort(f);
}

/** One readable line of what is being asked, plus an optional muted line of context. */
function Summary({ item }) {
  const s = item.summary;
  let main;
  const extra = [];
  switch (item.objectType) {
    case 'leave_request': {
      const days = Number(s.days);
      main = s.fromTime ? (
        <>
          {String(s.leaveTypeName ?? s.leaveType)}, {dateRange(s.from, s.to)}, {String(s.fromTime)}–{String(s.toTime)}{' '}
          <Text span c="dimmed">
            ({String(s.hours)} h, {String(s.days)} of a day)
          </Text>
        </>
      ) : (
        <>
          {String(s.leaveTypeName ?? s.leaveType)}, {dateRange(s.from, s.to)}
          {s.halfDay ? ' (half day)' : ''}{' '}
          <Text span c="dimmed">
            ({String(s.days)} {days === 1 ? 'day' : 'days'})
          </Text>
        </>
      );
      extra.push(
        <Text key="bal" size="xs" c="dimmed">
          Balance {Number(s.balanceNow ?? 0).toFixed(1)} to {Number(s.balanceAfter ?? 0).toFixed(1)}
        </Text>,
      );
      if (Array.isArray(s.teamOverlap) && s.teamOverlap.length)
        extra.push(
          <Text key="ov" c="var(--hj-warning-text)" size="xs">
            Also off: {s.teamOverlap.join(', ')}
          </Text>,
        );
      if (s.reason)
        extra.push(
          <Text key="r" size="xs" c="dimmed">
            “{String(s.reason)}”
          </Text>,
        );
      if (s.hasAttachment)
        extra.push(
          <Anchor key="att" size="xs" href={leaveApi.attachmentUrl(item.objectId)} target="_blank" rel="noopener">
            Open the attached certificate
          </Anchor>,
        );
      break;
    }
    case 'regularisation_request': {
      const KIND = {
        wfh: 'Working from home',
        missed_punch: 'Missed punch',
        on_duty: 'On duty elsewhere',
        half_day: 'Half day',
        shift_change: 'Shift change',
      };
      const kind = KIND[String(s.kind)] ?? String(s.kind).replace(/_/g, ' ');
      main = (
        <>
          {kind.charAt(0).toUpperCase() + kind.slice(1)} on {fmtDateShort(String(s.local_date))}
          {s.punch_time
            ? `, ${String(s.punch_direction ?? '').toLowerCase() === 'in' ? 'clock-in' : 'clock-out'} at ${fmtTime(String(s.punch_time))}`
            : ''}
        </>
      );
      if (s.reason)
        extra.push(
          <Text key="r" size="xs" c="dimmed">
            “{String(s.reason)}”
          </Text>,
        );
      break;
    }
    case 'ot_request':
      main = (
        <>
          {minutesToHm(Number(s.requested_min))} overtime on {fmtDateShort(String(s.local_date))}
        </>
      );
      if (s.reason)
        extra.push(
          <Text key="r" size="xs" c="dimmed">
            “{String(s.reason)}”
          </Text>,
        );
      break;
    case 'payroll_run':
      main = (
        <>
          {String(s.run_type).charAt(0).toUpperCase() + String(s.run_type).slice(1)} run for{' '}
          {bsMonthLabel(Number(s.bs_year), Number(s.bs_month))}
        </>
      );
      extra.push(
        <Text key="p" size="xs" c="dimmed">
          {String(s.payslips)} payslips
        </Text>,
        <Text key="n" size="xs" c="dimmed">
          Net {fmtMoney(String(s.total_net))}
        </Text>,
      );
      break;
    case 'timesheet':
      main = (
        <>
          {minutesToHm(Number(s.totalMin))} logged, {dateRange(s.weekStart, s.weekEnd)}
        </>
      );
      extra.push(
        <Text key="a" size="xs" c="dimmed">
          Attended {minutesToHm(Number(s.attendanceMin ?? 0))}
        </Text>,
      );
      if (Array.isArray(s.projects) && s.projects.length)
        extra.push(
          <Text key="p" size="xs" c="dimmed">
            {s.projects.map((x) => `${x.name} ${minutesToHm(x.min)}`).join(' · ')}
          </Text>,
        );
      if (s.note)
        extra.push(
          <Text key="r" size="xs" c="dimmed">
            “{String(s.note)}”
          </Text>,
        );
      break;
    case 'shift_swap':
      main = (
        <>
          Swap shifts with {String(s.colleague_name)} on {fmtDateShort(String(s.local_date))}{' '}
          <Text span c="dimmed">
            ({String(s.requester_shift_code ?? 'Off')} ⇄ {String(s.colleague_shift_code ?? 'Off')})
          </Text>
        </>
      );
      if (s.reason)
        extra.push(
          <Text key="r" size="xs" c="dimmed">
            “{String(s.reason)}”
          </Text>,
        );
      if (s.colleague_note)
        extra.push(
          <Text key="n" size="xs" c="dimmed">
            {String(s.colleague_name)}: “{String(s.colleague_note)}”
          </Text>,
        );
      break;
    case 'letter_request':
      main = <>{String(s.letter ?? 'Letter')} requested</>;
      if (s.purpose)
        extra.push(
          <Text key="p" size="xs" c="dimmed">
            For {String(s.purpose)}
          </Text>,
        );
      if (s.addressed_to)
        extra.push(
          <Text key="a" size="xs" c="dimmed">
            To {String(s.addressed_to)}
          </Text>,
        );
      break;
    case 'job_requisition':
      main = (
        <>
          Hire {String(s.headcount ?? 1)} × {String(s.title ?? '')}
          {s.department ? ` for ${String(s.department)}` : ''}
        </>
      );
      if (s.salary_min || s.salary_max)
        extra.push(
          <Text key="b" size="xs" c="dimmed">
            Budget NPR{' '}
            {[s.salary_min, s.salary_max]
              .filter(Boolean)
              .map((x) => fmtMoney(String(x), { decimals: 0, currency: false }))
              .join('–')}{' '}
            a month
          </Text>,
        );
      if (s.justification)
        extra.push(
          <Text key="r" size="xs" c="dimmed">
            “{String(s.justification)}”
          </Text>,
        );
      break;
    case 'job_offer':
      main = (
        <>
          Offer to {String(s.candidate ?? '')} as {String(s.designation ?? '')}
        </>
      );
      extra.push(
        <Text key="p" size="xs" c="dimmed">
          {fmtMoney(String(s.salary ?? 0))} a month
        </Text>,
        <Text key="j" size="xs" c="dimmed">
          Joins {fmtDateShort(String(s.join_date))}
        </Text>,
      );
      break;
    case 'profile_change':
      main = <ProfileChangeSummary summary={s} />;
      break;
    case 'training_nomination':
      main = (
        <>
          Join {String(s.course_title)}
          {s.starts_at ? ` on ${fmtDateShort(String(s.starts_at).slice(0, 10))}` : ''}
        </>
      );
      if (Number(s.cost) > 0)
        extra.push(
          <Text key="c" size="xs" c="dimmed">
            Cost {fmtMoney(String(s.cost))}
          </Text>,
        );
      if (s.reason)
        extra.push(
          <Text key="r" size="xs" c="dimmed">
            “{String(s.reason)}”
          </Text>,
        );
      break;
    case 'tax_declaration': {
      const fy = Number(s.fiscalYearStart);
      const parts = [
        ['Life insurance', s.lifePremium],
        ['Health insurance', s.healthPremium],
        ['CIT a month', s.citMonthly],
        ['Other retirement', s.otherRetirementAnnual],
        ['Medical', s.medicalCost],
        ['Donations', s.donation],
      ];
      main = (
        <>
          Tax savings for FY {fy}/{String(fy + 1).slice(-2)}:{' '}
          {parts
            .filter(([, v]) => Number(v) > 0)
            .map(([k, v]) => `${k} ${fmtMoney(String(v))}`)
            .join(', ') || 'nothing declared'}
        </>
      );
      extra.push(
        <Text key="p" size="xs" c="dimmed">
          {Number(s.proofs ?? 0)} proof file(s)
        </Text>,
      );
      if (s.note)
        extra.push(
          <Text key="n" size="xs" c="dimmed">
            “{String(s.note)}”
          </Text>,
        );
      extra.push(
        <Text key="h" size="xs" c="dimmed">
          Check the receipts under Payroll, Tax declarations
        </Text>,
      );
      break;
    }
    case 'device_command_request':
      // CLEAR LOG deletes every punch stored on the terminal; a second person approves it (SEC-B-20).
      main = (
        <>
          {String(s.command)} on {String(s.deviceName ?? s.serialNo)}
          {s.deviceName ? ` (${String(s.serialNo)})` : ''}, asked by {String(s.requestedBy)}
        </>
      );
      extra.push(
        <Text key="r" size="xs" c="dimmed">
          “{String(s.reason)}”
        </Text>,
        <Text key="w" size="xs" c="orange">
          Deletes every punch stored on the terminal. Approve only if they have all reached Hajiri.
        </Text>,
      );
      break;
    case 'attendance_change_request': {
      // Hand-entered attendance past the day's limits waits for a second person (hajiri/attendance_tools/second_approval.py).
      const over = { rows: `${s.limits?.rows} rows`, employees: `${s.limits?.employees} people`, days: `${s.limits?.days} dates` };
      main =
        s.kind === 'manual_punch' ? (
          <>
            Manual {String(s.direction).toLowerCase() === 'in' ? 'clock-in' : 'clock-out'} for {String(s.employeeName ?? 'an employee')} on{' '}
            {fmtDateShort(s.localDate)} at {String(s.time ?? '')}
          </>
        ) : (
          <>Attendance upload {s.filename ? String(s.filename) : ''}</>
        );
      extra.push(
        <Text key="c" size="xs" c="dimmed">
          {Number(s.rows ?? 0)} rows, {Number(s.employees ?? 0)} people, {Number(s.days ?? 0)} dates, entered by{' '}
          {String(s.requestedBy ?? 'HR')}
        </Text>,
      );
      if (Array.isArray(s.over) && s.over.length)
        extra.push(
          <Text key="o" size="xs" c="orange">
            Over the day&apos;s limit of {s.over.map((k) => over[k] ?? k).join(' and ')}
          </Text>,
        );
      if (s.reason)
        extra.push(
          <Text key="r" size="xs" c="dimmed">
            “{String(s.reason)}”
          </Text>,
        );
      break;
    }
    case 'probation_review':
    case 'resignation':
      // The lifecycle module words these itself (hajiri/lifecycle/api.py probation_summary, resignation_summary).
      main = <>{String(s.headline ?? typeLabel(item.objectType))}</>;
      if (s.detail)
        extra.push(
          <Text key="d" size="xs" c="dimmed">
            {String(s.detail)}
          </Text>,
        );
      if (s.note)
        extra.push(
          <Text key="n" size="xs" c="dimmed">
            “{String(s.note)}”
          </Text>,
        );
      break;
    default: {
      // HR actions waiting for a second HR user carry the same from/to lines as a profile change.
      if (isHrAction(item.objectType)) {
        main = <ProfileChangeSummary summary={s} />;
        break;
      }
      const x = expenseSummary(item.objectType, item.objectId, s);
      if (x) {
        main = x.main;
        extra.push(...x.extra);
        break;
      }
      // A request type this page has no words for yet: its headline when the module gives one, else its plain fields
      // in words (never raw JSON or ids).
      if (s?.headline) {
        main = <>{String(s.headline)}</>;
        if (s.detail)
          extra.push(
            <Text key="d" size="xs" c="dimmed">
              {String(s.detail)}
            </Text>,
          );
        break;
      }
      const fields = summaryFields(s, { fmtDate: fmtDateShort });
      main = fields.length ? (
        <>{fields.map(([k, v]) => `${k}: ${v}`).join(' · ')}</>
      ) : (
        <Text span c="dimmed">
          Open Details to see the request.
        </Text>
      );
    }
  }
  if (item.routing?.length)
    extra.push(
      <Text key="route" size="xs" c="orange">
        {item.routing.join('. ')}
      </Text>,
    );
  return (
    <>
      <Text size="sm">{main}</Text>
      {extra.length ? (
        <Group gap="md" wrap="wrap" style={{ rowGap: 2 }}>
          {extra}
        </Group>
      ) : null}
    </>
  );
}

export default function ApprovalsPage() {
  const q = useQuery(() => wfApi.inbox(), []);
  const canOpen = useCanOpen();
  const [reject, setReject] = useState(null);
  const [reason, setReason] = useState('');
  // Deciding instead of the step's own approver (HR over a line manager, an admin anywhere) needs a reason.
  const [override, setOverride] = useState(null);
  const [overrideReason, setOverrideReason] = useState('');
  const [detail, setDetail] = useState(null);
  const [busy, setBusy] = useState(null);
  const [progress, setProgress] = useState(null);
  const [confirmBulk, setConfirmBulk] = useState(false);
  const [outcome, setOutcome] = useState(null);
  // The type filter is in the URL (kind=leave_request), so the Overview and links can open one type directly.
  const [filters, setFilters] = useUrlFilters({ kind: 'all' });
  const kind = filters.kind;
  const items = q.data?.items ?? [];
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

  const rejectFb = useFormFeedback();
  const overrideFb = useFormFeedback();
  /** Approves; a failure is thrown to the caller (the override dialog shows it in the form). */
  const approveNow = async (it, why) => {
    setBusy(it.instanceId);
    try {
      await wfApi.approve(it.instanceId, why ? { reason: why } : undefined);
      toast.ok('Approved.');
      setOverride(null);
      await q.reload();
    } finally {
      setBusy(null);
    }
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
    setBusy(reject.instanceId);
    try {
      await wfApi.reject(reject.instanceId, reason);
      toast.ok('Rejected.');
      setReject(null);
      setReason('');
      await q.reload();
    } finally {
      setBusy(null);
    }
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
      if (busy) return;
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
      {q.loading && items.length === 0 ? <LoadingState label="Loading your approvals" lines={3} height={56} /> : null}
      {!q.loading && !q.error && items.length === 0 ? (
        <EmptyState
          title="You're all caught up"
          hint="New requests from your team, and requests routed to you, show up here."
          icon={<IconCircleCheck size={20} stroke={1.6} />}
        />
      ) : null}
      {!q.loading && !q.error && items.length > 0 && shown.length === 0 ? (
        <EmptyState
          title={`No ${what} are waiting for you`}
          hint="Show every type to see the rest."
          action={{ label: 'Show all requests', onClick: () => setFilters({ kind: 'all' }) }}
        />
      ) : null}

      {shown.length ? (
        <Text size="xs" c="dimmed" id="approvals-keys">
          Keyboard: on a request, <kbd>J</kbd> and <kbd>K</kbd> move, <kbd>A</kbd> approves, <kbd>R</kbd> rejects and <kbd>Enter</kbd> opens
          the details.
        </Text>
      ) : null}
      {shown.length ? (
        <Paper withBorder style={{ overflow: 'hidden' }} ref={listRef} role="list" aria-label={`Requests waiting for you, ${shown.length}`}>
          {shown.map((it, idx) => {
            const name = it.employee?.nameEn ?? 'Unknown employee';
            const profile = it.employee ? `/employees/${it.employee.id}` : null;
            return (
              <Fragment key={it.instanceId}>
                {idx > 0 ? <Divider color="var(--hj-line-soft)" aria-hidden /> : null}
                <Group
                  px="md"
                  py="sm"
                  gap="md"
                  wrap="wrap"
                  align="flex-start"
                  role="listitem"
                  className="hj-approval"
                  data-approval
                  tabIndex={idx === current ? 0 : -1}
                  aria-label={`${name}, ${typeLabel(it.objectType).toLowerCase()}, sent ${relativeTime(it.createdAt)}`}
                  aria-describedby="approvals-keys"
                  aria-keyshortcuts="J K A R Enter"
                  onFocus={() => setActive(idx)}
                  onKeyDown={(e) => onCardKey(e, it, idx)}
                >
                  <PersonAvatar name={name} size={36} />
                  <Stack gap={3} style={{ flex: 1, minWidth: 220 }}>
                    <Group gap={8} wrap="wrap">
                      {profile && canOpen(profile) ? (
                        <Anchor component={Link} to={profile} size="sm" fw={500} c="inherit">
                          {name}
                        </Anchor>
                      ) : (
                        <Text size="sm" fw={500}>
                          {name}
                        </Text>
                      )}
                      <NepaliName>{it.employee?.nameNe}</NepaliName>
                      {it.employee ? (
                        <Text size="xs" c="dimmed">
                          {it.employee.empCode}
                        </Text>
                      ) : null}
                      {it.summary?.kind === 'wfh' ? (
                        <Badge color="gray" size="sm">
                          Work from home
                        </Badge>
                      ) : (
                        <Badge color="gray" size="sm">
                          {typeLabel(it.objectType)}
                        </Badge>
                      )}
                    </Group>
                    <Summary item={it} />
                  </Stack>
                  <Stack gap={8} align="flex-end" style={{ marginLeft: 'auto' }}>
                    <Text size="xs" c="dimmed" ta="right" title={`Sent ${fmtDateShort(it.createdAt)} at ${fmtTime(it.createdAt)}`}>
                      Sent {relativeTime(it.createdAt)}
                      {it.totalSteps > 1 ? `, step ${it.step + 1} of ${it.totalSteps}` : ''}
                    </Text>
                    {it.override ? (
                      <span className="hj-note" title="You would decide instead of the approver for this step; a reason is required.">
                        <IconUserShield size={14} stroke={1.7} aria-hidden />
                        Deciding for {it.stepLabel ?? 'the approver'}
                      </span>
                    ) : null}
                    <Group gap={6} wrap="nowrap">
                      <Button variant="subtle" color="gray" size="xs" onClick={() => void openDetail(it)}>
                        Details
                      </Button>
                      <Button
                        variant="default"
                        size="xs"
                        leftSection={<IconX size={14} stroke={1.8} />}
                        disabled={busy === it.instanceId || busy === 'bulk'}
                        onClick={() => openReject(it)}
                      >
                        Reject
                      </Button>
                      <Button
                        size="xs"
                        leftSection={<IconCheck size={14} stroke={1.8} />}
                        loading={busy === it.instanceId}
                        disabled={busy === 'bulk'}
                        onClick={() => approve(it)}
                      >
                        Approve
                      </Button>
                    </Group>
                  </Stack>
                </Group>
              </Fragment>
            );
          })}
        </Paper>
      ) : null}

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
            <Group gap="xs">
              <Text size="sm" c="dimmed">
                Approval chain:
              </Text>
              <Text size="sm">{detail.instance.steps.map((s) => s.role).join(', then ')}</Text>
            </Group>
            <Group gap="xs">
              <Text size="sm" c="dimmed">
                State:
              </Text>
              <Text size="sm">{detail.instance.state.charAt(0).toUpperCase() + detail.instance.state.slice(1)}</Text>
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
