import { ActionIcon, Button, Group, Modal, Paper, Select, SimpleGrid, Stack, Text, Textarea, TextInput, Tooltip } from '@mantine/core';
import { IconAlertTriangle, IconCalendarEvent, IconChevronLeft, IconChevronRight, IconClockEdit, IconLock } from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { attendance as attApi, regularisation as regApi, shifts as shiftApi } from '../../api';
import { bsMonthBounds } from '@/lib/bs-calendar';
import { useAuth } from '../../auth/AuthProvider';
import { Field, StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { liveStatus, StatusBadge, statusLabel, toneColor } from '../../components/StatusBadge';
import { useI18n } from '../../i18n';
import { bsMonthGrid, holidayMap, nextMonth, prevMonth, safe } from '../../lib/bs';
import { adSpanLabel } from '../../components/BsDatePicker';
import { bsMonthLabel, fmtDateLong, fmtTime, minutesToHm, nptInstant, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { describeFlag, sourceLabel } from './HomePage';
import { ApprovalChainPreview } from '../../components/ApprovalChainPreview';
import { FormError, FormShell, UnsavedChangesGuard, useFormFeedback } from '../../components/form';
import { LatePenaltyNote } from '../attendance-tools/HomeAttendanceExtras';

export function CorrectionForm({ employeeId, date, onDone }) {
  const { t } = useI18n();
  const [kind, setKind] = useState('missed_punch');
  const [time, setTime] = useState('18:00');
  const [direction, setDirection] = useState('out');
  const [reason, setReason] = useState('');
  const [shiftId, setShiftId] = useState(null);
  const shifts = useQuery(() => shiftApi.list(), []);
  const [busy, setBusy] = useState(false);
  const fb = useFormFeedback();
  const timeOk = /^([01]\d|2[0-3]):[0-5]\d$/.test(time);
  // The form's own checks (UX-005), keyed like the server's fields.
  const validate = () => ({
    punchTime: kind === 'missed_punch' && !timeOk ? 'Use HH:MM, for example 09:30' : null,
    shiftId: kind === 'shift_change' && !shiftId ? 'Choose the shift you worked' : null,
    reason: reason.trim().length >= 3 ? null : 'Give a reason of at least 3 characters',
  });
  const submit = async () => {
    setBusy(true);
    try {
      const punchTime = nptInstant(date, time);
      await regApi.create({
        employeeId,
        localDate: date,
        kind,
        reason,
        ...(kind === 'missed_punch' ? { punchTime, punchDirection: direction } : {}),
        ...(kind === 'shift_change' && shiftId ? { shiftId } : {}),
      });
      toast.ok('Correction request sent. Your manager will see it in their inbox.');
      onDone();
    } finally {
      setBusy(false);
    }
  };
  return (
    <FormShell feedback={fb} validate={validate} onSubmit={submit} gap="md" aria-label="Attendance correction">
      <UnsavedChangesGuard when={!!reason.trim() && !fb.submitting} message="Your correction request has not been sent." />
      <Select
        label="What needs correcting?"
        value={kind}
        onChange={(v) => v && setKind(v)}
        allowDeselect={false}
        data={[
          { value: 'missed_punch', label: 'I forgot to clock in or out' },
          { value: 'wfh', label: 'I worked from home' },
          { value: 'on_duty', label: 'I was on duty elsewhere' },
          { value: 'half_day', label: 'I worked a half day' },
          { value: 'shift_change', label: 'I worked a different shift' },
        ]}
      />
      {kind === 'missed_punch' ? (
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <Select
            label="Missing entry"
            value={direction}
            onChange={(v) => v && setDirection(v)}
            allowDeselect={false}
            data={[
              { value: 'in', label: 'Clock-in' },
              { value: 'out', label: 'Clock-out' },
            ]}
          />
          <TextInput
            label="Time"
            value={time}
            onChange={(e) => {
              setTime(e.currentTarget.value);
              fb.clear('punchTime');
            }}
            placeholder="HH:MM"
            required
            error={(time && !timeOk ? 'Use HH:MM, for example 09:30' : undefined) ?? fb.errors.punchTime}
          />
        </SimpleGrid>
      ) : null}
      {kind === 'shift_change' ? (
        <Select
          label="Shift worked"
          value={shiftId}
          onChange={(v) => {
            setShiftId(v);
            fb.clear('shiftId');
          }}
          required
          error={fb.errors.shiftId}
          placeholder="Choose a shift"
          data={(shifts.data?.shifts ?? []).map((s) => ({ value: s.id, label: `${s.name_en || s.code}, ${s.start} to ${s.end}` }))}
        />
      ) : null}
      <Textarea
        label={t('reason')}
        required
        value={reason}
        onChange={(e) => {
          setReason(e.currentTarget.value);
          fb.clear('reason');
        }}
        error={fb.errors.reason}
        autosize
        minRows={2}
        description="Your manager sees this when reviewing the request."
      />
      <ApprovalChainPreview objectType="regularisation_request" employeeId={employeeId} />
      <FormError feedback={fb} title="Request not sent" />
      <Group justify="flex-end">
        <Button type="submit" loading={busy}>
          Send request
        </Button>
      </Group>
    </FormShell>
  );
}

const CORRECTION_KIND = {
  wfh: 'Work from home',
  missed_punch: 'Missed punch',
  on_duty: 'On duty elsewhere',
  half_day: 'Half day',
  shift_change: 'Shift change',
};
const correctionLabel = (r) => {
  const base = CORRECTION_KIND[r.kind] ?? r.kind.replace(/_/g, ' ');
  if (!r.punch_time) return base;
  const dir = r.punch_direction === 'in' ? 'clock-in' : r.punch_direction ? 'clock-out' : '';
  return `${base}, ${dir ? `${dir} ` : ''}at ${fmtTime(r.punch_time)}`;
};
const CORRECTION_STATUS = { pending: 'Waiting', approved: 'Approved', rejected: 'Rejected', cancelled: 'Cancelled' };

/**
 * The employee's own month. URL filters: `month` = the BS month as YYYY-MM (default the current month) and `show` =
 * present|late|leave|absent|missing|ot, which highlights those days in the calendar (the numbers on the strip set it).
 */
export default function MyAttendancePage() {
  const { user } = useAuth();
  const [params] = useSearchParams();
  const todayIso = todayNpt();
  const todayBs = safe(todayIso);
  const [f, setF] = useUrlFilters({ month: '', show: '' });
  const ym = useMemo(() => {
    const m = /^(\d{4})-(\d{2})$/.exec(f.month);
    if (m && Number(m[2]) >= 1 && Number(m[2]) <= 12) return { year: Number(m[1]), month: Number(m[2]) };
    return { year: todayBs?.year ?? 2083, month: todayBs?.month ?? 1 };
  }, [f.month, todayBs?.year, todayBs?.month]);
  const setYm = ({ year, month }) =>
    setF({ month: todayBs && year === todayBs.year && month === todayBs.month ? '' : `${year}-${String(month).padStart(2, '0')}` });
  const bounds = useMemo(() => {
    try {
      return bsMonthBounds(ym.year, ym.month);
    } catch {
      return null;
    }
  }, [ym]);
  const employeeId = user?.employeeId ?? '';
  const days = useQuery(() => attApi.days(employeeId, bounds.startAd, bounds.endAd), [employeeId, bounds?.startAd], {
    enabled: !!employeeId && !!bounds,
  });
  const punches = useQuery(() => attApi.punches(employeeId, bounds.startAd, bounds.endAd), [employeeId, bounds?.startAd], {
    enabled: !!employeeId && !!bounds,
  });
  const cal = useQuery(() => shiftApi.calendar(bounds.startAd, bounds.endAd, employeeId), [employeeId, bounds?.startAd], {
    enabled: !!employeeId && !!bounds,
  });
  const regs = useQuery(() => regApi.list({ scope: 'own', from: bounds.startAd, to: bounds.endAd }), [employeeId, bounds?.startAd], {
    enabled: !!employeeId && !!bounds,
  });
  const [selected, setSelected] = useState(null);
  const [correct, setCorrect] = useState(false);
  const [withdraw, setWithdraw] = useState(null);
  useEffect(() => {
    if (params.get('correct')) {
      setSelected(todayNpt());
      setCorrect(true);
      // Drop it from the URL so that a later filter change (month, highlighted days) does not reopen the form.
      setF({ correct: '' });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params]);

  const byDate = new Map((days.data?.days ?? []).map((d) => [d.local_date, d]));
  const pByDate = new Map();
  for (const p of punches.data?.punches ?? []) {
    const k = p.local_date ?? '';
    pByDate.set(k, [...(pByDate.get(k) ?? []), p]);
  }
  const holidays = holidayMap(cal.data?.days);
  // Days off follow the employee's roster and weekly-off days (the server's calendar), not a fixed Saturday.
  const offDays = cal.data?.weeklyOffDays;
  const offKey = (offDays ?? [6]).join(',');
  const offByDate = new Map((cal.data?.days ?? []).map((d) => [d.date, d.weeklyOff]));
  const grid = useMemo(() => {
    try {
      return bsMonthGrid(ym.year, ym.month, offKey ? offKey.split(',').map(Number) : []);
    } catch {
      return [];
    }
  }, [ym, offKey]);
  const isOff = (c) => offByDate.get(c.ad) ?? c.weeklyOff;
  const sel = selected ? byDate.get(selected) : undefined;
  const selPunches = selected ? (pByDate.get(selected) ?? []) : [];
  const statusOf = (d) =>
    liveStatus(d.status, { date: d.local_date, today: todayIso, lastOut: d.last_out, firstIn: d.first_in }) ?? d.status;

  const rows = days.data?.days ?? [];
  // One rule per number on the strip; the same rule highlights its days in the calendar.
  const SHOW = {
    present: (d) => ['Present', 'WFH', 'Travel', 'HalfDay', 'Working'].includes(statusOf(d)),
    late: (d) => d.late_min > 0,
    leave: (d) => ['OnLeave', 'HalfDayLeave'].includes(statusOf(d)),
    absent: (d) => statusOf(d) === 'Absent',
    missing: (d) => statusOf(d) === 'Incomplete',
    ot: (d) => (d.ot_min ?? 0) > 0,
  };
  const show = SHOW[f.show] ? f.show : '';
  const n = (k) => rows.filter(SHOW[k]).length;
  const lateDays = n('late');
  const otMin = rows.reduce((a, d) => a + (d.ot_min ?? 0), 0);
  const missing = n('missing');
  const absent = n('absent');
  const highlighted = (ad) => {
    const d = byDate.get(ad);
    return !!show && !!d && SHOW[show](d);
  };
  const stat = (key, label, value, help, extra = {}) => ({
    key,
    label,
    value,
    help,
    onClick: () => setF({ show: show === key ? '' : key }),
    active: show === key,
    ...extra,
  });
  const corrections = regs.data?.requests ?? [];
  const dayCorrections = selected ? corrections.filter((r) => r.local_date === selected) : [];

  return (
    <Stack gap="lg">
      <PageHeader
        title="My attendance"
        subtitle={
          bounds
            ? `${adSpanLabel(bounds.startAd, bounds.endAd)} in the Gregorian calendar. Select a day to see its details or request a correction.`
            : undefined
        }
        actions={
          <Group gap={6} wrap="nowrap">
            <ActionIcon variant="default" size="lg" aria-label="Previous month" onClick={() => setYm(prevMonth(ym.year, ym.month))}>
              <IconChevronLeft size={16} stroke={1.6} />
            </ActionIcon>
            <Text fw={700} size="sm" w={130} ta="center">
              {bsMonthLabel(ym.year, ym.month)}
            </Text>
            <ActionIcon variant="default" size="lg" aria-label="Next month" onClick={() => setYm(nextMonth(ym.year, ym.month))}>
              <IconChevronRight size={16} stroke={1.6} />
            </ActionIcon>
            {todayBs && (todayBs.year !== ym.year || todayBs.month !== ym.month) ? (
              <Button variant="subtle" onClick={() => setYm({ year: todayBs.year, month: todayBs.month })}>
                This month
              </Button>
            ) : null}
          </Group>
        }
      />

      <StatStrip
        label="This month"
        stats={[
          stat('present', 'Present days', n('present'), 'Days you worked, from home, or a half day.'),
          stat(
            'late',
            'Late days',
            lateDays,
            'Days you clocked in after your shift start and grace time.',
            lateDays > 0 ? { tone: 'warn' } : {},
          ),
          stat('leave', 'On leave', n('leave'), 'Days of full-day or half-day leave.'),
          stat('absent', 'Absent', absent, 'Working days with no attendance and no leave.', absent > 0 ? { tone: 'bad' } : {}),
          stat('missing', 'Missing clock-out', missing, 'Days with a clock-in but no clock-out.', missing > 0 ? { tone: 'warn' } : {}),
          stat('ot', 'Overtime', minutesToHm(otMin), 'Overtime found from your punches this month, before approval.'),
        ]}
      />
      {show ? (
        <Text size="sm" c="dimmed">
          Highlighting {n(show)} {n(show) === 1 ? 'day' : 'days'} in the calendar.{' '}
          <Button variant="subtle" size="compact-sm" onClick={() => setF({ show: '' })}>
            Show all
          </Button>
        </Text>
      ) : null}
      <LatePenaltyNote bsYear={ym.year} bsMonth={ym.month} />

      <Paper withBorder p="sm" style={{ overflowX: 'auto' }}>
        {/* Seven columns fit a 320 px phone without scrolling sideways; a day stays a tall target (72 px). */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7, minmax(32px, 1fr))', gap: 'clamp(3px, 1vw, 4px)' }}>
          {['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map((d, i) => (
            <Text
              key={d}
              ta="center"
              className="mono"
              fz={10.5}
              c={i === 6 ? 'var(--hj-bad)' : 'dimmed'}
              py={4}
              style={{ letterSpacing: '0.08em', textTransform: 'uppercase' }}
            >
              {d}
            </Text>
          ))}
          {grid.map((c) => {
            const d = byDate.get(c.ad);
            const hol = holidays.get(c.ad);
            const st = d ? statusOf(d) : null;
            const isToday = c.ad === todayIso;
            const isSel = selected === c.ad;
            const adDay = Number(c.ad.slice(8, 10));
            return (
              <button
                key={c.ad}
                type="button"
                onClick={() => {
                  setSelected(c.ad);
                  setCorrect(false);
                }}
                disabled={!c.inMonth}
                className="hj-cal-cell"
                // Named by what it shows (WCAG 2.5.3, UX-013): the day, then hidden words that complete the date.
                style={{
                  minHeight: 72,
                  borderRadius: 8,
                  textAlign: 'left',
                  font: 'inherit',
                  // Days of other months and, while a filter is on, the days it does not pick are drawn in the
                  // secondary text colour instead of being faded (UX-017: never mute by opacity).
                  color: !c.inMonth || (show && !highlighted(c.ad)) ? 'var(--mantine-color-dimmed)' : 'inherit',
                  border: isSel || highlighted(c.ad) ? '1px solid var(--hj-hydro)' : '1px solid var(--hj-line-soft)',
                  boxShadow: isSel || highlighted(c.ad) ? '0 0 0 1px var(--hj-hydro)' : undefined,
                  background: isOff(c) || hol?.off ? 'var(--hj-canvas)' : 'var(--hj-surface)',
                  cursor: c.inMonth ? 'pointer' : 'default',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 2,
                }}
              >
                {/* Side by side where there is room; on a phone the English date wraps under the Nepali day. */}
                <Group justify="space-between" wrap="wrap" gap={0} rowGap={0}>
                  <span
                    className="hj-day num"
                    data-size="sm"
                    data-today={isToday || undefined}
                    style={isToday ? undefined : { color: isOff(c) || hol?.off ? 'var(--hj-bad)' : undefined }}
                  >
                    {c.bs.day}
                    <span className="hj-visually-hidden"> {fmtDateLong(c.ad).replace(/^\d+\s*/, '')}, AD</span>
                  </span>
                  <Text className="mono" fz={10} c="dimmed">
                    {adDay === 1 || c === grid[0]
                      ? `${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][Number(c.ad.slice(5, 7)) - 1]} ${adDay}`
                      : adDay}
                  </Text>
                </Group>
                {d && d.late_min > 0 ? (
                  <Tooltip label={`${d.late_min} min late`}>
                    <Text size="xs" c="var(--hj-warn)" className="num" visibleFrom="sm">
                      {d.late_min} min late
                    </Text>
                  </Tooltip>
                ) : null}
                {st ? (
                  <Group gap={5} wrap="nowrap" visibleFrom="md">
                    <span className="hj-dot" style={{ background: toneColor(st) }} aria-hidden />
                    <Text size="xs" truncate title={statusLabel(st)}>
                      {statusLabel(st)}
                    </Text>
                  </Group>
                ) : hol ? (
                  <Text size="xs" c="dimmed" truncate visibleFrom="md" title={hol.label}>
                    {hol.label}
                  </Text>
                ) : null}
                {st || hol ? (
                  <Group hiddenFrom="md">
                    {st ? <span className="hj-dot" style={{ background: toneColor(st) }} aria-hidden title={statusLabel(st)} /> : null}
                    <span className="hj-visually-hidden">{st ? statusLabel(st) : hol.label}</span>
                  </Group>
                ) : null}
                {d?.first_in ? (
                  <Text size="xs" c="dimmed" className="num" visibleFrom="sm">
                    {fmtTime(d.first_in)}
                    {d.last_out ? `–${fmtTime(d.last_out)}` : ''}
                  </Text>
                ) : null}
              </button>
            );
          })}
        </div>
      </Paper>

      {corrections.length ? (
        <Paper withBorder p="md">
          <Text fw={600} mb="xs">
            Your correction requests this month
          </Text>
          <Stack gap={0}>
            {corrections.map((r, i) => (
              <Group
                key={r.id}
                justify="space-between"
                wrap="wrap"
                gap="xs"
                py={8}
                style={i > 0 ? { borderTop: '1px solid var(--hj-line-soft)' } : undefined}
              >
                <div>
                  <Text size="sm" fw={500}>
                    {fmtDateLong(r.local_date)}: {correctionLabel(r)}
                  </Text>
                  {r.reason ? (
                    <Text size="xs" c="dimmed" lineClamp={1}>
                      {r.reason}
                    </Text>
                  ) : null}
                </div>
                <Group gap="xs" wrap="nowrap">
                  <StatusBadge status={r.status} label={CORRECTION_STATUS[r.status] ?? r.status} />
                  {r.status === 'pending' ? (
                    <Button size="xs" variant="subtle" color="red" onClick={() => setWithdraw(r)}>
                      Cancel request
                    </Button>
                  ) : null}
                </Group>
              </Group>
            ))}
          </Stack>
        </Paper>
      ) : null}

      <ConfirmDialog
        opened={!!withdraw}
        title="Cancel this correction request?"
        message={withdraw ? `Your request for ${fmtDateLong(withdraw.local_date)} (${correctionLabel(withdraw)}) is withdrawn.` : ''}
        confirmLabel="Cancel request"
        onClose={() => setWithdraw(null)}
        onConfirm={async () => {
          try {
            await regApi.cancel(withdraw.id);
            toast.ok('Correction request cancelled.');
            setWithdraw(null);
            await regs.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
      />

      <Modal
        opened={!!selected}
        onClose={() => setSelected(null)}
        title={selected ? <Text fw={600}>{fmtDateLong(selected)}</Text> : ''}
        size="lg"
        centered
        classNames={{ header: 'hj-modal-head-centred' }}
      >
        {selected ? (
          <Stack>
            <Group gap="sm">
              <StatusBadge status={sel ? statusOf(sel) : holidays.get(selected)?.off ? 'Holiday' : null} late={sel?.late_min ?? null} />
            </Group>
            {holidays.get(selected) ? (
              <Group gap={6}>
                <IconCalendarEvent size={16} stroke={1.6} color="var(--hj-muted)" />
                <Text size="sm">{holidays.get(selected).label}</Text>
              </Group>
            ) : null}
            {sel ? (
              <SimpleGrid cols={{ base: 2, sm: 4 }}>
                <Field label="First clock-in">{fmtTime(sel.first_in)}</Field>
                <Field label="Last clock-out">{fmtTime(sel.last_out)}</Field>
                <Field label="Worked">{minutesToHm(sel.worked_min)}</Field>
                <Field label="Overtime">{minutesToHm(sel.ot_min)}</Field>
              </SimpleGrid>
            ) : null}
            {sel?.flags?.length ? (
              <Stack gap={4}>
                {sel.flags.map((f, i) => (
                  <Group key={i} gap={6} wrap="nowrap" align="flex-start">
                    <IconAlertTriangle size={16} stroke={1.6} color="var(--hj-warn)" style={{ flex: 'none', marginTop: 1 }} />
                    <Text size="sm" c="dimmed">
                      {describeFlag(f)}
                    </Text>
                  </Group>
                ))}
              </Stack>
            ) : null}
            <div>
              <Text size="sm" fw={600} mb={6}>
                Clock-ins and clock-outs
              </Text>
              {selPunches.length ? (
                <Paper withBorder>
                  {selPunches.map((p, i) => (
                    <Group
                      key={p.id}
                      justify="space-between"
                      wrap="nowrap"
                      px="sm"
                      py={8}
                      style={i > 0 ? { borderTop: '1px solid var(--hj-line-soft)' } : undefined}
                    >
                      <Group gap={10} wrap="nowrap">
                        <Text size="sm" fw={500} className="num" {...(p.superseded ? { c: 'dimmed', td: 'line-through' } : {})}>
                          {fmtTime(p.punched_at)}
                        </Text>
                        <Text size="sm" {...(p.superseded ? { c: 'dimmed', td: 'line-through' } : {})}>
                          {p.direction === 'in' ? 'Clock-in' : p.direction === 'out' ? 'Clock-out' : 'Unpaired'}
                        </Text>
                      </Group>
                      <Text size="xs" c="dimmed" ta="right">
                        {[sourceLabel(p.source), p.verify_mode, p.device_sn].filter(Boolean).join(', ')}
                        {p.superseded ? ' (replaced)' : ''}
                      </Text>
                    </Group>
                  ))}
                </Paper>
              ) : (
                <Text size="sm" c="dimmed">
                  No clock-ins or clock-outs on this day.
                </Text>
              )}
            </div>
            {dayCorrections.length ? (
              <Stack gap={4}>
                <Text size="sm" fw={600}>
                  Correction requests
                </Text>
                {dayCorrections.map((r) => (
                  <Group key={r.id} justify="space-between" wrap="nowrap" gap="xs">
                    <Text size="sm">{correctionLabel(r)}</Text>
                    <Group gap="xs" wrap="nowrap">
                      <StatusBadge status={r.status} label={CORRECTION_STATUS[r.status] ?? r.status} />
                      {r.status === 'pending' ? (
                        <Button size="xs" variant="subtle" color="red" onClick={() => setWithdraw(r)}>
                          Cancel
                        </Button>
                      ) : null}
                    </Group>
                  </Group>
                ))}
              </Stack>
            ) : null}
            {sel?.locked_at ? (
              <Group gap={6} wrap="nowrap">
                <IconLock size={16} stroke={1.6} color="var(--hj-muted)" />
                <Text size="sm" c="dimmed">
                  This day is locked for payroll, so it can no longer be corrected here. If your pay for it was wrong, ask HR to correct it
                  in a later pay run.
                </Text>
              </Group>
            ) : correct ? (
              <Paper withBorder p="md">
                <Text fw={600} mb="sm">
                  Attendance correction
                </Text>
                <CorrectionForm
                  employeeId={employeeId}
                  date={selected}
                  onDone={() => {
                    setCorrect(false);
                    setSelected(null);
                    void regs.reload();
                  }}
                />
              </Paper>
            ) : (
              <Group justify="flex-end">
                <Button variant="default" leftSection={<IconClockEdit size={16} stroke={1.6} />} onClick={() => setCorrect(true)}>
                  Request correction
                </Button>
              </Group>
            )}
          </Stack>
        ) : null}
      </Modal>
    </Stack>
  );
}
