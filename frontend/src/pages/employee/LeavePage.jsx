import {
  Alert,
  Anchor,
  Badge,
  Button,
  Group,
  Modal,
  NumberInput,
  Paper,
  Radio,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
  TextInput,
  Timeline,
  Tooltip,
  UnstyledButton,
} from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconChevronDown, IconChevronRight, IconFileUpload, IconPlus } from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import { leave as leaveApi, shifts as shiftApi } from '../../api';
import { ApiError } from '../../api/client';
import { useAuth } from '../../auth/AuthProvider';
import { DateField } from '../../components/BsDatePicker';
import { LEAVE_FILE_TYPES_TEXT } from '../../api/files';
import { FileUpload } from '../../components/FileUpload';
import { DataTable } from '../../components/DataTable';
import { Field, StatStrip } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { StatusBadge, statusLabel } from '../../components/StatusBadge';
import { holidayMap } from '../../lib/bs';
import { fmtAd, fmtDateShort, fmtTime, NPT_OFFSET_MIN, todayNpt, addDays } from '../../lib/format';
import { toast } from '../../lib/toast';
import { reasonRequired, ruleMessage, stillOffered, typeOptions, windowAndMinimum } from '../../lib/leaveRequestRules';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { ApprovalChainPreview } from '../../components/ApprovalChainPreview';
import { EmployeePicker } from '../../components/EmployeePicker';
import { SandwichPolicyModal } from '../../components/leave/SandwichPolicy';
import { FormError, FormShell, UnsavedChangesGuard, useFormFeedback } from '../../components/form';

/** A certificate uploaded as a file (older requests carry a reference text instead). */
const FILE_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const fmtDays = (n) => `${Number.isInteger(n) ? n : Math.round(n * 1000) / 1000} ${n === 1 ? 'day' : 'days'}`;

/** "13 Oct 2026, 10:17" in Nepal time. */
function fmtStamp(iso) {
  if (!iso) return '—';
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return '—';
  return `${fmtAd(new Date(ms + NPT_OFFSET_MIN * 60_000).toISOString())}, ${fmtTime(iso)}`;
}

function dateRange(from, to) {
  return from === to ? fmtAd(from) : `${fmtDateShort(from)} to ${fmtAd(to)}`;
}

const CAL_KEY = 'hj-filter-calendar';
const readCalendar = () => {
  try {
    return window.localStorage.getItem(CAL_KEY) === 'ad' ? 'ad' : 'bs';
  } catch {
    return 'bs';
  }
};

/** Days as RigoHR writes them next to the dates and the type: "1 day", "0.125 day", "3 days". */
const dayChip = (n) => {
  const v = Math.round(Number(n ?? 0) * 1000) / 1000;
  return `${v} ${v > 1 ? 'days' : 'day'}`;
};

/** 'HH:MM' plus minutes, or null past midnight. */
function addMinutes(hhmm, minutes) {
  if (!/^\d{2}:\d{2}$/.test(hhmm ?? '')) return null;
  const t = Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3, 5)) + minutes;
  if (minutes <= 0 || t >= 24 * 60) return null;
  return `${String(Math.floor(t / 60)).padStart(2, '0')}:${String(t % 60).padStart(2, '0')}`;
}

function spanDays(from, to) {
  if (!from || !to || to < from) return 0;
  return Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000) + 1;
}

/**
 * The leave request form, laid out as RigoHR's Assign Leave (employee self-service and HR or a manager on someone's
 * behalf): Dates (from and to, in the Nepali or English calendar, with the days counted and the Sandwich Policy
 * window), Leave type (with the days left), Whole Day / First Half / Second Half / Hours for a single day (Hours as
 * "from … for … hour … minutes"), Reason, Substitute in my absence, Upload Documents and the approval chain.
 */
export function LeaveApplyForm({
  employeeId,
  onDone,
  onCancel,
  initialTypeId = null,
  initialDate = null,
  submitLabel = 'Send request',
  onPopup,
  assign = false, // HR assigns the leave: approved at once, or sent for approval (LV-9)
  editing = null, // an approved request being edited by HR: its row (LV-10)
}) {
  // Only the types the person can be given on the first day (LV-8): their gender, status and the type's own switches.
  // HR assigning also sees the ones employees cannot request. The full list is kept for a request being edited.
  const types = useQuery(() => leaveApi.types(), []);
  const [from, setFrom] = useState(editing?.from_date ?? initialDate ?? todayNpt());
  const eligible = useQuery(() => leaveApi.eligibleTypes({ employeeId, on: from }), [employeeId, from]);
  const balances = useQuery(() => leaveApi.balances(employeeId), [employeeId]);
  const [typeId, setTypeId] = useState(editing?.leave_type_id ?? initialTypeId);
  const [to, setTo] = useState(editing?.to_date ?? initialDate ?? todayNpt());
  const [calendar, setCalendarState] = useState(readCalendar);
  const [duration, setDuration] = useState(editing ? (editing.half_day ?? (editing.hours != null ? 'hours' : 'full')) : 'full');
  const [fromTime, setFromTime] = useState(editing?.from_time ?? '10:00');
  const [durH, setDurH] = useState(editing?.hours != null ? Math.floor(Number(editing.hours)) : 1);
  const [durM, setDurM] = useState(editing?.hours != null ? Math.round((Number(editing.hours) % 1) * 60) : 0);
  const [reason, setReason] = useState(editing?.reason ?? '');
  // Compensatory leave: "Add balance" claims the days worked instead of taking leave (LV-11).
  const [claim, setClaim] = useState(false);
  // Assign Leave: "Approve now" files it approved with HR as the decider; "Send for approval" follows the chain.
  const [approveNow, setApproveNow] = useState(true);
  const [substituteId, setSubstituteId] = useState(null);
  const [attachment, setAttachment] = useState(null); // the uploaded document {id, filename, ...}
  const [preview, setPreview] = useState(null);
  const [previewError, setPreviewError] = useState(null);
  const [suggestion, setSuggestion] = useState(null);
  const [busy, setBusy] = useState(false);
  const [sandwichOpen, setSandwichOpen] = useState(false);
  const [approvalOpen, setApprovalOpen] = useState(false);
  const fb = useFormFeedback();
  const [sent, setSent] = useState(false);
  // Mantine closes every open modal on Escape (a window listener), so a window holding this form ignores Escape while
  // the Sandwich Policy popup is open: Escape then closes only the popup.
  useEffect(() => {
    onPopup?.(sandwichOpen);
  }, [sandwichOpen]); // eslint-disable-line react-hooks/exhaustive-deps
  const cal = useQuery(() => shiftApi.calendar(addDays(todayNpt(), -60), addDays(todayNpt(), 120), employeeId), [employeeId]);
  const holidays = useMemo(() => new Map([...holidayMap(cal.data?.days)].map(([d, h]) => [d, h.label])), [cal.data]);

  const editingType = editing ? (types.data?.types ?? []).find((lt) => lt.id === editing.leave_type_id) : null;
  const offered = eligible.data?.types;
  const selectedType = (offered ?? []).find((lt) => lt.id === typeId) ?? (types.data?.types ?? []).find((lt) => lt.id === typeId);
  // A choice the person is no longer offered (another first day, another person) is dropped, never sent.
  useEffect(() => {
    if (!offered || !typeId || editing?.leave_type_id === typeId) return;
    if (!stillOffered(offered, typeId)) setTypeId(null);
  }, [offered]); // eslint-disable-line react-hooks/exhaustive-deps
  const canClaim = !editing && !!selectedType?.comp_claims;
  const isClaim = claim && canClaim;
  const single = !!from && from === to;
  const canHalf = single && (isClaim || !!selectedType?.allow_half_day);
  const canHours = single && !isClaim && !!selectedType?.allow_hourly && preview?.hourlyRules?.enabled !== false;
  const mode =
    (duration === 'hours' && canHours) || ((duration === 'first_half' || duration === 'second_half') && canHalf) ? duration : 'full';
  const minutes = (Number(durH) || 0) * 60 + (Number(durM) || 0);
  const toTime = mode === 'hours' ? addMinutes(fromTime, minutes) : null;
  const rules = preview?.hourlyRules ?? { hoursPerDay: 8, maxHours: 2 };
  const shape = () => ({
    ...(mode === 'first_half' || mode === 'second_half' ? { halfDay: mode } : {}),
    ...(mode === 'hours' && toTime ? { fromTime, toTime } : {}),
  });

  // The type's own rules, shown before sending (LV-8): the window, the least days and the reason. HR assigning skips the
  // first two, as the server does.
  const needReason = reasonRequired(selectedType);
  const ruleProblems = useMemo(
    () =>
      windowAndMinimum(selectedType, {
        from,
        today: todayNpt(),
        days: preview?.days ?? null,
        wholeDay: mode === 'full' && !isClaim,
        assign,
      }),
    [selectedType, from, preview, mode, isClaim, assign],
  );

  const setCalendar = (c) => {
    setCalendarState(c);
    try {
      window.localStorage.setItem(CAL_KEY, c);
    } catch {
      /* storage blocked: the choice lasts for this visit */
    }
  };

  useEffect(() => {
    if (!typeId || !from || !to || to < from || (mode === 'hours' && !toTime)) {
      setPreview((p) => (p && mode === 'hours' ? p : null));
      setPreviewError(mode === 'hours' && typeId && !toTime ? 'Give a start time and how long, ending before midnight.' : null);
      return;
    }
    let alive = true;
    leaveApi
      .preview({ employeeId, leaveTypeId: typeId, from, to, ...shape(), ...(isClaim ? { kind: 'add' } : {}) })
      .then((p) => {
        if (!alive) return;
        setPreview(p);
        setPreviewError(null);
      })
      .catch((e) => {
        if (!alive) return;
        setPreview(null);
        setPreviewError(e?.message ?? 'These dates cannot be requested.');
      });
    return () => {
      alive = false;
    };
  }, [typeId, from, to, mode, employeeId, fromTime, toTime, isClaim]); // eslint-disable-line react-hooks/exhaustive-deps

  const bal = (id) => balances.data?.balances.find((b) => b.leaveTypeId === id);
  const left = preview?.available ?? bal(typeId)?.available;
  // The form's own checks (UX-005): each problem is shown at its field, and the button always answers.
  const validate = () => ({
    from: from ? null : 'Choose the first day',
    to: !to ? 'Choose the last day' : from && to < from ? 'The last day is before the first' : null,
    leaveTypeId: typeId ? null : 'Choose a leave type',
    fromTime: mode === 'hours' && !toTime ? 'Give a start time and how long, ending before midnight' : null,
    reason:
      reason.trim() || (!needReason && !isClaim)
        ? null
        : isClaim
          ? 'Say what the compensatory leave is for'
          : 'Say why you are taking leave',
    ...(ruleMessage(ruleProblems, 'from') ? { from: ruleMessage(ruleProblems, 'from') } : {}),
  });
  const submit = async () => {
    setBusy(true);
    setSuggestion(null);
    try {
      const body = {
        employeeId,
        leaveTypeId: typeId,
        from,
        to,
        ...shape(),
        reason: reason.trim(),
        ...(substituteId && !isClaim ? { substituteId } : {}),
        ...(attachment ? { attachmentKey: attachment.id } : {}),
        ...(isClaim ? { kind: 'add' } : {}),
      };
      const r = editing
        ? await leaveApi.edit(editing.id, body)
        : assign
          ? await leaveApi.assign({ ...body, approveNow })
          : await leaveApi.request(body);
      const overlap = r.teamOverlap.length ? ` ${r.teamOverlap.join(', ')} are also off; the manager will see this.` : '';
      toast.ok(
        editing
          ? `Leave changed. ${r.explanation}`
          : assign && approveNow
            ? `Leave assigned and approved. ${r.explanation}`
            : `${r.explanation}${overlap}`,
        editing ? 'Leave edited' : assign && approveNow ? 'Leave assigned' : isClaim ? 'Compensatory leave requested' : 'Leave requested',
      );
      setSent(true);
      onDone();
    } catch (e) {
      if (e instanceof ApiError && e.suggestion && typeof e.suggestion === 'object') {
        const s = e.suggestion;
        setSuggestion({ msg: e.message, paidDays: s.paidDays, lwpDays: s.lwpDays });
      } else throw e; // shown at the field it names, or above the buttons
    } finally {
      setBusy(false);
    }
  };

  const durationOptions = [
    { value: 'full', label: 'Whole day', show: true },
    { value: 'first_half', label: 'First half', show: canHalf },
    { value: 'second_half', label: 'Second half', show: canHalf },
    { value: 'hours', label: 'Hours', show: canHours },
  ].filter((o) => o.show);

  return (
    <FormShell feedback={fb} validate={validate} onSubmit={submit} aria-label="Leave request">
      <UnsavedChangesGuard when={!sent && !editing && (!!reason.trim() || !!attachment)} message="Your leave request has not been sent." />
      {assign && !editing ? (
        <Radio.Group value={approveNow ? 'now' : 'send'} onChange={(v) => setApproveNow(v === 'now')} aria-label="After saving">
          <Group gap="lg">
            <Radio value="now" label="Approve now" />
            <Radio value="send" label="Send for approval" />
          </Group>
        </Radio.Group>
      ) : null}
      {assign && approveNow && !editing ? (
        <Text size="xs" c="dimmed" mt={-6}>
          The leave is approved at once with your name as the approver; the approval chain is skipped and the days come off the balance.
        </Text>
      ) : null}
      {editing ? (
        <Text size="xs" c="dimmed">
          The approved leave is cancelled, its days returned, and this replaces it, approved by you.
        </Text>
      ) : null}
      {/* The two dates are one question, so they are grouped under their name (UX-005: "Dates *" was plain text). */}
      <fieldset className="hj-fieldset">
        <legend>
          {isClaim ? 'Day worked' : 'Dates'}{' '}
          <span className="hj-required" aria-hidden>
            *
          </span>
        </legend>
        <Group gap="sm" wrap="wrap" align="flex-start">
          <Group gap={0} wrap="nowrap" className="hj-date-range">
            <DateField
              value={from}
              onChange={(d) => {
                setFrom(d);
                if (d && (!to || to < d)) setTo(d);
                fb.clear('from');
                fb.clear('to');
              }}
              calendar={calendar}
              display="iso"
              placeholder="yyyy-mm-dd"
              aria-label="From date"
              holidays={holidays}
              required
              error={fb.errors.from || ruleMessage(ruleProblems, 'from')}
              w={150}
            />
            <DateField
              value={to}
              onChange={(d) => {
                setTo(d);
                fb.clear('to');
              }}
              calendar={calendar}
              display="iso"
              placeholder="yyyy-mm-dd"
              aria-label="To date"
              holidays={holidays}
              {...(from ? { minDate: from } : {})}
              required
              error={fb.errors.to}
              w={150}
            />
            <Tooltip
              label={calendar === 'bs' ? 'Nepali calendar (BS). Switch to English (AD)' : 'English calendar (AD). Switch to Nepali (BS)'}
            >
              <Button
                variant="default"
                px={10}
                className="mono"
                onClick={() => setCalendar(calendar === 'bs' ? 'ad' : 'bs')}
                aria-label={
                  calendar === 'bs'
                    ? 'BS: dates are in the Nepali calendar; switch to English (AD)'
                    : 'AD: dates are in the English calendar; switch to Nepali (BS)'
                }
              >
                {calendar === 'bs' ? 'BS' : 'AD'}
              </Button>
            </Tooltip>
          </Group>
          {from && to && to >= from ? (
            <Badge variant="light" color="gray" size="lg" radius="sm" className="num" tt="none" fw={500}>
              {dayChip(preview && mode !== 'hours' ? preview.days : spanDays(from, to))}
            </Badge>
          ) : null}
          <Button variant="light" color="gray" onClick={() => setSandwichOpen(true)} disabled={!preview}>
            Sandwich policy
          </Button>
        </Group>
      </fieldset>
      <Group gap="sm" align="flex-end" wrap="wrap">
        <Select
          label="Leave type"
          required
          clearable
          value={typeId}
          onChange={(v) => {
            setTypeId(v);
            fb.clear('leaveTypeId');
          }}
          placeholder="Choose a leave type"
          error={fb.errors.leaveTypeId}
          data={typeOptions(offered, editingType)}
          nothingFoundMessage={eligible.loading ? 'Loading' : 'No leave type is open to this person on that day'}
          w={260}
        />
        {typeId && left !== undefined && left !== null ? (
          <Badge variant="light" color="gray" size="lg" radius="sm" className="num" tt="none" fw={500} mb={4}>
            {dayChip(left)} leave
          </Badge>
        ) : null}
      </Group>
      {ruleMessage(ruleProblems, 'days') ? (
        <Text size="sm" c="orange.8">
          {ruleMessage(ruleProblems, 'days')}
        </Text>
      ) : null}
      {canClaim ? (
        <Radio.Group value={isClaim ? 'add' : 'take'} onChange={(v) => setClaim(v === 'add')} aria-label="Compensatory leave">
          <Group gap="lg">
            <Radio value="take" label="Take leave" />
            <Radio value="add" label="Add balance" />
          </Group>
        </Radio.Group>
      ) : null}
      {durationOptions.length > 1 ? (
        <Radio.Group value={mode} onChange={setDuration} aria-label="Duration">
          <Group gap="lg">
            {durationOptions.map((o) => (
              <Radio key={o.value} value={o.value} label={o.label} />
            ))}
          </Group>
        </Radio.Group>
      ) : null}
      {mode === 'hours' ? (
        <Stack gap={4}>
          <Group gap="xs" align="center" wrap="wrap">
            <Text size="sm">from</Text>
            <TextInput
              type="time"
              value={fromTime}
              onChange={(e) => {
                setFromTime(e.currentTarget.value);
                fb.clear('fromTime');
              }}
              step={300}
              w={130}
              aria-label="From time"
              error={fb.errors.fromTime || fb.errors.toTime}
            />
            <Text size="sm">for</Text>
            <NumberInput value={durH} onChange={setDurH} min={0} max={23} allowDecimal={false} w={80} aria-label="Hours of leave" />
            <Text size="sm">hour</Text>
            <NumberInput
              value={durM}
              onChange={setDurM}
              min={0}
              max={59}
              step={5}
              allowDecimal={false}
              w={80}
              aria-label="Minutes of leave"
            />
            <Text size="sm">minutes</Text>
          </Group>
          <Text size="xs" c="dimmed">
            {toTime ? `Until ${toTime}. ` : ''}1 hour = {Math.round((1 / (rules.hoursPerDay || 8)) * 1000) / 1000} day
            {rules.maxHours ? `; at most ${rules.maxHours} hours a request` : ''}.
          </Text>
        </Stack>
      ) : null}
      {preview && isClaim ? (
        <Alert variant="light" color="gray" p="sm">
          <Text size="sm" fw={600}>
            {fmtDays(preview.days)} will be added
          </Text>
          <Text size="sm" c="dimmed">
            {preview.explanation}. Balance now: {Math.round(preview.balance * 1000) / 1000} days.
          </Text>
        </Alert>
      ) : preview ? (
        <Alert variant="light" color={preview.balanceAfter < 0 ? 'orange' : 'gray'} p="sm">
          <Text size="sm" fw={600}>
            {preview.hours
              ? `${preview.hours} ${preview.hours === 1 ? 'hour' : 'hours'} (${preview.days} of a day)`
              : fmtDays(preview.days)}{' '}
            will be deducted
          </Text>
          <Text size="sm" c="dimmed">
            {preview.explanation}.
            {preview.bridge ? ` Also, ${preview.bridge.explanation.charAt(0).toLowerCase()}${preview.bridge.explanation.slice(1)}.` : ''}
          </Text>
          <Text size="sm" mt={4}>
            Balance after this request:{' '}
            <Text span fw={600} className="num">
              {Math.round(preview.balanceAfter * 1000) / 1000}
            </Text>{' '}
            of {Math.round(preview.available * 1000) / 1000} days
          </Text>
        </Alert>
      ) : previewError ? (
        <Text size="sm" c="orange.8">
          {previewError}
        </Text>
      ) : null}
      {suggestion ? (
        <Alert variant="light" color="orange" title="Not enough balance">
          <Text size="sm">{suggestion.msg}</Text>
          <Text size="sm" c="dimmed" mt={4}>
            {suggestion.paidDays} paid and {suggestion.lwpDays} unpaid can be taken. Change the dates, or request the unpaid part as leave
            without pay.
          </Text>
        </Alert>
      ) : null}
      <Textarea
        label="Reason"
        required={needReason || isClaim}
        value={reason}
        onChange={(e) => {
          setReason(e.currentTarget.value);
          fb.clear('reason');
        }}
        error={fb.errors.reason}
        autosize
        minRows={3}
        maxLength={1000}
      />
      {isClaim ? null : (
        <EmployeePicker
          label="Substitute in my absence"
          placeholder="Search by name"
          value={substituteId}
          onChange={(v) => setSubstituteId(v)}
          filter={({ options, search }) =>
            options.filter((o) => o.value !== employeeId && o.label.toLowerCase().includes(search.trim().toLowerCase()))
          }
          clearable
        />
      )}
      <Stack gap={4}>
        <Text size="sm" fw={500}>
          Supporting document
        </Text>
        <Paper withBorder p="sm" radius="md">
          <Group gap="sm" wrap="nowrap" align="center">
            <IconFileUpload size={22} stroke={1.5} aria-hidden />
            <div style={{ flex: 1 }}>
              <Text size="sm">Upload image or document</Text>
              <Text size="xs" c="dimmed">
                {LEAVE_FILE_TYPES_TEXT}.{' '}
                {selectedType?.certificate_after_days != null
                  ? `Required for more than ${selectedType.certificate_after_days} consecutive days of ${selectedType.name_en}.`
                  : ''}{' '}
                Only the employee, the manager, the approvers and HR can open it.
              </Text>
            </div>
            <FileUpload purpose="leave_certificate" value={attachment} onChange={setAttachment} label="Upload" />
          </Group>
        </Paper>
      </Stack>
      {(assign && approveNow) || editing ? null : (
        <Stack gap={6}>
          <UnstyledButton onClick={() => setApprovalOpen((o) => !o)} aria-expanded={approvalOpen}>
            <Group gap={4}>
              <Text size="sm" fw={500}>
                Approval
              </Text>
              {approvalOpen ? <IconChevronDown size={16} stroke={1.6} /> : <IconChevronRight size={16} stroke={1.6} />}
            </Group>
          </UnstyledButton>
          {approvalOpen ? <ApprovalChainPreview objectType="leave_request" employeeId={employeeId} /> : null}
        </Stack>
      )}
      <FormError feedback={fb} title="Request not sent" />
      <Group justify="flex-end">
        {onCancel ? (
          <Button variant="default" onClick={onCancel}>
            Cancel
          </Button>
        ) : null}
        <Button type="submit" loading={busy || fb.submitting}>
          {submitLabel}
        </Button>
      </Group>
      <SandwichPolicyModal
        opened={sandwichOpen}
        onClose={() => setSandwichOpen(false)}
        preview={preview}
        typeName={selectedType?.name_en}
      />
    </FormShell>
  );
}

/**
 * The employee's balances and requests. URL filter: `type` = a leave type id; a balance number on the strip sets it,
 * showing that type's requests and offering to request it.
 */
export default function LeavePage() {
  const { user } = useAuth();
  const employeeId = user?.employeeId ?? '';
  const balances = useQuery(() => leaveApi.balances(employeeId), [employeeId], { enabled: !!employeeId });
  const requests = useQuery(() => leaveApi.requests({ scope: 'own' }), [employeeId], { enabled: !!employeeId });
  // ?request=true (Home's "Request time off") opens the request form straight away (UX-016).
  const [f, setF] = useUrlFilters({ type: '', request: false });
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!f.request || !employeeId) return;
    setOpen(true);
    setF({ request: false });
  }, [f.request, employeeId]); // eslint-disable-line react-hooks/exhaustive-deps
  const [popup, setPopup] = useState(false); // the Sandwich Policy popup is open over the drawer
  const [detail, setDetail] = useState(null);

  const cancel = async (r) => {
    try {
      await leaveApi.cancel(r.id);
      toast.ok('Request cancelled.');
      await Promise.all([requests.reload(), balances.reload()]);
    } catch (e) {
      toast.err(e, 'Could not cancel');
    }
  };
  const shown = (balances.data?.balances ?? []).filter((b) => b.paid || b.balance !== 0);
  const picked = (balances.data?.balances ?? []).find((b) => b.leaveTypeId === f.type);
  const allRequests = requests.data?.requests ?? [];
  const rows = picked ? allRequests.filter((r) => r.leave_type_id === picked.leaveTypeId) : allRequests;

  return (
    <Stack gap="lg">
      <PageHeader
        title="Time off"
        subtitle="Your balances for this fiscal year and every request you've made."
        actions={
          <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setOpen(true)} disabled={!employeeId}>
            Request time off
          </Button>
        }
      />

      {shown.length ? (
        <StatStrip
          stats={shown.map((b) => ({
            key: b.leaveTypeId,
            label: b.nameEn,
            value: b.available.toFixed(1),
            hint: b.pending > 0 ? `days available, ${b.pending} pending` : 'days available',
            help: `Days of ${b.nameEn} you can still request: your balance less requests waiting for approval. Shows your ${b.nameEn} requests.`,
            onClick: () => setF({ type: f.type === b.leaveTypeId ? '' : b.leaveTypeId }),
            active: f.type === b.leaveTypeId,
          }))}
        />
      ) : null}

      <div>
        <SectionTitle
          actions={
            picked ? (
              <Group gap="xs">
                <Button size="xs" variant="subtle" onClick={() => setF({ type: '' })}>
                  Show all types
                </Button>
                <Button size="xs" variant="light" leftSection={<IconPlus size={14} stroke={1.6} />} onClick={() => setOpen(true)}>
                  Request {picked.nameEn}
                </Button>
              </Group>
            ) : undefined
          }
        >
          {picked ? `${picked.nameEn} requests` : 'Requests'}
        </SectionTitle>
        <DataTable
          rows={rows}
          rowKey={(r) => r.id}
          loading={requests.loading}
          error={requests.error}
          emptyTitle={picked ? `No ${picked.nameEn} requests` : 'No time off requested yet'}
          emptyHint="Use Request time off to ask for leave. Your manager is notified straight away."
          onRowClick={setDetail}
          columns={[
            {
              key: 'type',
              header: 'Type',
              render: (r) => (
                <Text size="sm" fw={500}>
                  {r.type_name}
                  {r.kind === 'add' ? (
                    <Text span size="sm" c="dimmed">
                      {' '}
                      added for days worked
                    </Text>
                  ) : null}
                </Text>
              ),
            },
            {
              key: 'dates',
              header: 'Dates',
              render: (r) => (
                <>
                  {dateRange(r.from_date, r.to_date)}
                  {r.half_day ? (
                    <Text span size="sm" c="dimmed">{` (${r.half_day === 'first_half' ? 'first half' : 'second half'})`}</Text>
                  ) : null}
                  {r.from_time ? <Text span size="sm" c="dimmed" className="num">{` ${r.from_time}–${r.to_time}`}</Text> : null}
                </>
              ),
            },
            {
              key: 'days',
              header: 'Days',
              render: (r) => (
                <span className="num">
                  {r.kind === 'add' ? '+' : ''}
                  {Number(r.days_requested)}
                  {r.hours ? <Text span size="xs" c="dimmed">{` (${Number(r.hours)} h)`}</Text> : null}
                </span>
              ),
              align: 'right',
            },
            {
              key: 'cert',
              header: 'Certificate',
              hideOnMobile: true,
              render: (r) =>
                FILE_ID.test(r.attachment_key ?? '') ? (
                  <Anchor
                    size="sm"
                    href={leaveApi.attachmentUrl(r.id)}
                    target="_blank"
                    rel="noopener noreferrer"
                    onClick={(e) => e.stopPropagation()}
                  >
                    Open
                  </Anchor>
                ) : null,
            },
            { key: 'status', header: 'Status', render: (r) => <StatusBadge status={r.status} /> },
            {
              key: 'actions',
              header: '',
              align: 'right',
              render: (r) =>
                r.status === 'pending' || (r.status === 'approved' && r.from_date > todayNpt()) ? (
                  <Button
                    size="xs"
                    variant="subtle"
                    color="red"
                    onClick={(e) => {
                      e.stopPropagation();
                      void cancel(r);
                    }}
                  >
                    Cancel request
                  </Button>
                ) : null,
            },
          ]}
        />
      </div>

      <Drawer opened={open} onClose={() => setOpen(false)} closeOnEscape={!popup} size="md" title={<Text fw={600}>Request time off</Text>}>
        {employeeId ? (
          <LeaveApplyForm
            onPopup={setPopup}
            key={picked?.leaveTypeId ?? 'any'}
            employeeId={employeeId}
            initialTypeId={picked?.leaveTypeId ?? null}
            onDone={() => {
              setOpen(false);
              void requests.reload();
              void balances.reload();
            }}
          />
        ) : null}
      </Drawer>

      <Modal opened={!!detail} onClose={() => setDetail(null)} title={<Text fw={600}>{detail?.type_name}</Text>} centered>
        {detail ? (
          <Stack>
            <SimpleGrid cols={2}>
              <Field label="Dates">{dateRange(detail.from_date, detail.to_date)}</Field>
              <Field label="Days">
                {Number(detail.days_requested)}
                {detail.half_day ? ` (${detail.half_day === 'first_half' ? 'first half' : 'second half'})` : ''}
                {detail.from_time ? ` (${detail.from_time}–${detail.to_time}, ${Number(detail.hours)} h)` : ''}
              </Field>
            </SimpleGrid>
            {detail.reason ? <Field label="Reason">{detail.reason}</Field> : null}
            <Timeline active={detail.status === 'pending' ? 0 : 1} bulletSize={14} lineWidth={1}>
              <Timeline.Item title="Submitted">
                <Text size="xs" c="dimmed">
                  {fmtStamp(detail.created_at)}
                </Text>
              </Timeline.Item>
              <Timeline.Item title={detail.status === 'pending' ? 'Waiting for your manager' : statusLabel(detail.status)}>
                <Text size="xs" c="dimmed">
                  {detail.decided_at ? fmtStamp(detail.decided_at) : 'Not decided yet'}
                </Text>
              </Timeline.Item>
              <Timeline.Item title="Balance updated" />
            </Timeline>
          </Stack>
        ) : null}
      </Modal>
    </Stack>
  );
}
