import {
  Alert,
  Anchor,
  Button,
  Drawer,
  Group,
  Modal,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
  Timeline,
} from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import { leave as leaveApi, shifts as shiftApi } from '../../api';
import { ApiError } from '../../api/client';
import { useAuth } from '../../auth/AuthProvider';
import { DateField } from '../../components/BsDatePicker';
import { FileUpload } from '../../components/FileUpload';
import { DataTable } from '../../components/DataTable';
import { Field, StatStrip } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { StatusBadge, statusLabel } from '../../components/StatusBadge';
import { holidayMap } from '../../lib/bs';
import { fmtAd, fmtDateShort, fmtTime, NPT_OFFSET_MIN, todayNpt, addDays } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { ApprovalChainPreview } from '../../components/ApprovalChainPreview';

/** A certificate uploaded as a file (older requests carry a reference text instead). */
const FILE_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const fmtDays = (n) => `${Number.isInteger(n) ? n : n.toFixed(1)} ${n === 1 ? 'day' : 'days'}`;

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

/** Reusable request form (employee self-service and HR/manager on behalf). */
export function LeaveApplyForm({ employeeId, onDone, initialTypeId = null }) {
  const types = useQuery(() => leaveApi.types(), []);
  const balances = useQuery(() => leaveApi.balances(employeeId), [employeeId]);
  const [typeId, setTypeId] = useState(initialTypeId);
  const [from, setFrom] = useState(todayNpt());
  const [to, setTo] = useState(todayNpt());
  const [half, setHalf] = useState(false);
  const [halfWhich, setHalfWhich] = useState('first_half');
  const [hourly, setHourly] = useState(false);
  const [fromTime, setFromTime] = useState('10:00');
  const [toTime, setToTime] = useState('12:00');
  const selectedType = (types.data?.types ?? []).find((lt) => lt.id === typeId);
  const canHourly = !!selectedType?.allow_hourly && !!from && from === to;
  const byHours = hourly && canHourly;
  const hourWindow = byHours ? { fromTime, toTime } : {};
  const [reason, setReason] = useState('');
  const [attachment, setAttachment] = useState(null); // the uploaded certificate {id, filename, ...}
  const [preview, setPreview] = useState(null);
  const [suggestion, setSuggestion] = useState(null);
  const [busy, setBusy] = useState(false);
  const cal = useQuery(() => shiftApi.calendar(addDays(todayNpt(), -60), addDays(todayNpt(), 120), employeeId), [employeeId]);
  const holidays = useMemo(() => new Map([...holidayMap(cal.data?.days)].map(([d, h]) => [d, h.label])), [cal.data]);

  useEffect(() => {
    if (!typeId || !from || !to || to < from) {
      setPreview(null);
      return;
    }
    if (byHours && !(fromTime < toTime)) {
      setPreview(null);
      return;
    }
    leaveApi
      .preview({ employeeId, leaveTypeId: typeId, from, to, ...(half && !byHours ? { halfDay: halfWhich } : {}), ...hourWindow })
      .then(setPreview)
      .catch(() => setPreview(null));
  }, [typeId, from, to, half, halfWhich, employeeId, byHours, fromTime, toTime]); // eslint-disable-line react-hooks/exhaustive-deps

  const bal = (id) => balances.data?.balances.find((b) => b.leaveTypeId === id);
  const submit = async () => {
    if (!typeId || !from || !to) return;
    setBusy(true);
    setSuggestion(null);
    try {
      const r = await leaveApi.request({
        employeeId,
        leaveTypeId: typeId,
        from,
        to,
        ...(half && !byHours ? { halfDay: halfWhich } : {}),
        ...hourWindow,
        ...(reason ? { reason } : {}),
        ...(attachment ? { attachmentKey: attachment.id } : {}),
      });
      toast.ok(
        `${r.explanation}${r.teamOverlap.length ? ` ${r.teamOverlap.join(', ')} are also off; your manager will see this.` : ''}`,
        'Time off requested',
      );
      onDone();
    } catch (e) {
      if (e instanceof ApiError && e.suggestion && typeof e.suggestion === 'object') {
        const s = e.suggestion;
        setSuggestion({ msg: e.message, paidDays: s.paidDays, lwpDays: s.lwpDays });
      } else toast.err(e, 'Request not sent');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Stack>
      <Select
        label="Type"
        required
        value={typeId}
        onChange={setTypeId}
        placeholder="Choose a type of leave"
        data={(types.data?.types ?? []).map((lt) => {
          const b = bal(lt.id);
          return { value: lt.id, label: `${lt.name_en}${b ? ` (${b.available.toFixed(1)} days left)` : ''}` };
        })}
      />
      <SimpleGrid cols={{ base: 1, sm: 2 }}>
        <DateField
          label="From"
          value={from}
          onChange={(d) => {
            setFrom(d);
            if (d && (!to || to < d)) setTo(d);
          }}
          holidays={holidays}
          required
        />
        <DateField label="To" value={to} onChange={setTo} holidays={holidays} {...(from ? { minDate: from } : {})} required />
      </SimpleGrid>
      <Group gap="md" wrap="wrap">
        <Switch
          label="Half day"
          {...(!!from && !!to && from !== to ? { description: 'Only for a single day' } : {})}
          checked={half && !byHours}
          onChange={(e) => {
            setHalf(e.currentTarget.checked);
            if (e.currentTarget.checked) setHourly(false);
          }}
          disabled={!!from && !!to && from !== to}
        />
        {half && !byHours ? (
          <Select
            aria-label="Which half"
            value={halfWhich}
            onChange={(v) => v && setHalfWhich(v)}
            allowDeselect={false}
            data={[
              { value: 'first_half', label: 'First half' },
              { value: 'second_half', label: 'Second half' },
            ]}
            w={160}
          />
        ) : null}
        {selectedType?.allow_hourly ? (
          <Switch
            label="By the hour"
            {...(!canHourly ? { description: 'Only for a single day' } : { description: 'Leave for part of the day, e.g. 10:00 to 12:00' })}
            checked={byHours}
            disabled={!canHourly}
            onChange={(e) => {
              setHourly(e.currentTarget.checked);
              if (e.currentTarget.checked) setHalf(false);
            }}
          />
        ) : null}
      </Group>
      {byHours ? (
        <SimpleGrid cols={2}>
          <TextInput type="time" label="From" value={fromTime} onChange={(e) => setFromTime(e.currentTarget.value)} required step={900} />
          <TextInput
            type="time"
            label="To"
            value={toTime}
            onChange={(e) => setToTime(e.currentTarget.value)}
            required
            step={900}
            {...(fromTime && toTime && toTime <= fromTime ? { error: 'Must be after the start time' } : {})}
          />
        </SimpleGrid>
      ) : null}
      <ApprovalChainPreview objectType="leave_request" employeeId={employeeId} />
      {preview ? (
        <Alert variant="light" color={preview.balanceAfter < 0 ? 'orange' : 'gray'}>
          <Text size="sm" fw={600}>
            {preview.hours
              ? `${preview.hours} ${preview.hours === 1 ? 'hour' : 'hours'} (${preview.days} of a day)`
              : fmtDays(preview.days)}{' '}
            will be deducted
          </Text>
          <Text size="sm" c="dimmed">
            {preview.explanation}
            {preview.sandwichApplied ? ' Weekends or holidays between leave days are counted (sandwich rule).' : ''}
          </Text>
          {preview.bridge ? (
            <Text size="sm" c="dimmed" mt={4}>
              Also, {preview.bridge.explanation.charAt(0).toLowerCase()}
              {preview.bridge.explanation.slice(1)}.
            </Text>
          ) : null}
          <Text size="sm" mt={4}>
            Balance after this request:{' '}
            <Text span fw={600} className="num">
              {preview.balanceAfter.toFixed(1)}
            </Text>{' '}
            of {preview.available.toFixed(1)} days
          </Text>
        </Alert>
      ) : null}
      {suggestion ? (
        <Alert variant="light" color="orange" title="Not enough balance">
          <Text size="sm">{suggestion.msg}</Text>
          <Text size="sm" c="dimmed" mt={4}>
            You can take {suggestion.paidDays} paid and {suggestion.lwpDays} unpaid. Change the dates, or request the unpaid part as leave
            without pay.
          </Text>
        </Alert>
      ) : null}
      <Textarea
        label="Reason"
        description="Optional. Your manager sees this."
        value={reason}
        onChange={(e) => setReason(e.currentTarget.value)}
        autosize
        minRows={2}
      />
      <Stack gap={4}>
        <Text size="sm" fw={500}>
          Medical certificate
        </Text>
        <Text size="xs" c="dimmed">
          {selectedType?.certificate_after_days != null
            ? `Required for more than ${selectedType.certificate_after_days} consecutive days of ${selectedType.name_en}. A PDF or photo, up to 4 MB; only you, your manager, the approvers and HR can open it.`
            : 'Optional. A PDF or photo, up to 4 MB; only you, your manager, the approvers and HR can open it.'}
        </Text>
        <FileUpload purpose="leave_certificate" value={attachment} onChange={setAttachment} label="Upload certificate" />
      </Stack>
      <Group justify="flex-end">
        <Button loading={busy} disabled={!typeId || !from || !to} onClick={submit}>
          Send request
        </Button>
      </Group>
    </Stack>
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
  const [f, setF] = useUrlFilters({ type: '' });
  const [open, setOpen] = useState(false);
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

      <Drawer opened={open} onClose={() => setOpen(false)} position="right" size="md" title={<Text fw={600}>Request time off</Text>}>
        {employeeId ? (
          <LeaveApplyForm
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
