import { Anchor, Button, Grid, Group, Modal, Paper, Skeleton, Stack, Text, Textarea } from '@mantine/core';
import { IconCamera, IconClockEdit, IconHome, IconLogin2, IconLogout2 } from '@tabler/icons-react';
import { useEffect, useId, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  attendance as attApi,
  dashboard as dashApi,
  punch as punchApi,
  regularisation as regApi,
  remote as remoteApi,
  shifts as shiftApi,
} from '../../api';
import { ApiError } from '../../api/client';
import { useAuth } from '../../auth/AuthProvider';
import { PageHeader } from '../../components/PageHeader';
import { liveStatus, StatusBadge } from '../../components/StatusBadge';
import { EmptyState } from '../../components/EmptyState';
import { DateField } from '../../components/BsDatePicker';
import { CameraCapture } from '../../components/CameraCapture';
import { ClockHero } from '../../components/home/ClockHero';
import { dayGoal, directionLabel, workedFromPunches } from '../../components/home/home';
import { LeaveRings } from '../../components/home/LeaveRings';
import { MonthCalendar } from '../../components/home/MonthCalendar';
import { TodayCard } from '../../components/home/TodayCard';
import { useI18n } from '../../i18n';
import { addDays, fmtDateLong, fmtTime, greeting, minutesToHm, relativeTime, todayNpt } from '../../lib/format';
import { usageNote } from '../../lib/remoteFlexi';
import { toast } from '../../lib/toast';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { isOfflineError, queueOfflinePunch } from '../../lib/offlinePunch';
import { HomeTimer } from '../time/HomeTimer';
import { HomeFieldCard } from '../field/HomeFieldCard';
import { RelationsHomeCard } from '../../components/relations/RelationsHomeCard';
import { MyChecklistCard } from '../lifecycle/MyChecklistCard';
import { HomeCompanyCard } from '../../components/engage/HomeCompanyCard';
import { LateClockInModal, WhosOutCard } from '../attendance-tools/HomeAttendanceExtras';
import { MyTodoCard } from '../tasks/MyTodoCard';
import { SelfServiceCards } from '../../components/home/SelfServiceCards';
import { IfFeature } from '../../lib/features';
import { punchSource } from '../../lib/punchSource';

export function describeFlag(f) {
  switch (f.kind) {
    case 'Late':
      return `Late by ${f.minutes} min`;
    case 'EarlyOut':
      return `Left ${f.minutes} min early`;
    case 'MissingOut':
      return 'No clock-out yet';
    case 'DayOpen':
      return 'Your last scan of the day will be your clock-out';
    case 'UnpairedPunch':
      return 'A clock-in or clock-out could not be paired';
    case 'OTPreapprovalMissing':
      return `${f.rawMinutes} min overtime without pre-approval`;
    case 'OTCapExceeded':
      return `Overtime cap exceeded by ${f.minutes} min`;
    case 'HolidayWork':
      return `Worked on a holiday (${f.workedMin} min)`;
    case 'UnpaidLeave':
      return 'Unpaid leave';
    case 'UnpaidDayOff':
      return 'Counted as leave without pay';
    case 'HalfDayLeave':
      return 'Half-day leave';
    case 'AutoClockOut':
      return 'Clocked out automatically; request a correction if this is wrong';
    case 'ClockSkew':
      return 'Your device clock was off, so server time was used';
    case 'OutsideLocation':
      return 'Clocked outside your work location (flagged for review)';
    case 'NoLocation':
      return 'Location was not available';
    case 'Field':
      return 'Recorded on a field visit';
    case 'Kiosk':
      return 'Recorded at a kiosk';
    default:
      return f.kind;
  }
}

async function getPosition() {
  if (!('geolocation' in navigator)) return { denied: true };
  return new Promise((resolve) => {
    navigator.geolocation.getCurrentPosition(
      (p) => resolve({ lat: p.coords.latitude, lng: p.coords.longitude, accuracyM: Math.round(p.coords.accuracy), denied: false }),
      () => resolve({ denied: true }),
      { enableHighAccuracy: true, timeout: 8000, maximumAge: 30_000 },
    );
  });
}

// The words for a punch now live with the home's parts; the pages that read them from here still can.
export { directionLabel, sourceLabel } from '../../components/home/home';

// The page's two columns. The hero needs about 530 px to sit beside its figures, so on a laptop (lg) the main column
// takes two thirds and on a wide screen (xl) seven twelfths; below lg the day's cards stack. The month row splits from
// md already, since the calendar fits a narrower column.
const MAIN = { base: 12, lg: 8, xl: 7 };
const SIDE = { base: 12, lg: 4, xl: 5 };
const MONTH = { base: 12, md: 7, lg: 8, xl: 7 };
const MONTH_SIDE = { base: 12, md: 5, lg: 4, xl: 5 };

const requestKind = (k) =>
  ({
    leave: 'Time off',
    ot: 'Overtime',
    overtime: 'Overtime',
    regularisation: 'Attendance correction',
    correction: 'Attendance correction',
  })[k] ?? k.charAt(0).toUpperCase() + k.slice(1).replace(/_/g, ' ');

const CORRECTION = {
  wfh: 'Work from home',
  missed_punch: 'Missed punch',
  on_duty: 'On duty elsewhere',
  half_day: 'Half day',
  shift_change: 'Shift change',
};

/** Server details look like "2026-10-15 wfh", "2026-10-15 to 2026-10-17" or "2026-10-15 120 min"; say them in words. */
function describeRequest(r) {
  const dates = (r.detail.match(/\d{4}-\d{2}-\d{2}/g) ?? []).map(fmtDateLong);
  if (r.kind === 'regularisation') {
    const k = r.detail.replace(/^\d{4}-\d{2}-\d{2}\s*/, '');
    return { title: CORRECTION[k] ?? requestKind(r.kind), detail: dates[0] ?? r.detail };
  }
  if (r.kind === 'leave')
    return {
      title: 'Time off',
      detail: dates.length === 2 && dates[0] !== dates[1] ? `${dates[0]} to ${dates[1]}` : (dates[0] ?? r.detail),
    };
  if (r.kind === 'ot') {
    const m = /(\d+)\s*min/.exec(r.detail);
    return { title: 'Overtime', detail: `${dates[0] ?? ''}${m ? `, ${minutesToHm(Number(m[1]))}` : ''}` };
  }
  return { title: requestKind(r.kind), detail: r.detail };
}

export default function HomePage() {
  const { user } = useAuth();
  const { t } = useI18n();
  const canOpen = useCanOpen();
  const today = useQuery(() => punchApi.today(), [], { enabled: !!user?.employeeId });
  const me = useQuery(() => dashApi.me(), [], { enabled: !!user?.employeeId });
  const shifts = useQuery(() => shiftApi.list(), [], { enabled: !!user?.employeeId });
  const m = me.data?.month;
  // The days of this month for the calendar, once the dashboard has said which month that is.
  const monthDays = useQuery(() => attApi.days(user.employeeId, m.from, m.to), [user?.employeeId, m?.from, m?.to], {
    enabled: !!user?.employeeId && !!m?.from && !!m?.to,
  });
  const leaveTitle = useId();
  const pendingTitle = useId();
  const [busy, setBusy] = useState(false);
  // The direction of the punch just saved, while its check draws itself in the ring (about 1.2 s).
  const [justDone, setJustDone] = useState(null);
  useEffect(() => {
    if (!justDone) return undefined;
    const id = window.setTimeout(() => setJustDone(null), 1200);
    return () => window.clearTimeout(id);
  }, [justDone]);
  const [reasonOpen, setReasonOpen] = useState(null);
  const [lateBlocked, setLateBlocked] = useState(null);
  const [reason, setReason] = useState('');
  const [wfhOpen, setWfhOpen] = useState(false);
  const [wfhDate, setWfhDate] = useState(todayNpt());
  const [wfhReason, setWfhReason] = useState('');
  const [wfhBusy, setWfhBusy] = useState(false);
  // The person's remote category on the day (AT-22): a default day needs no request; the limits show what is used.
  const wfhRule = useQuery(() => remoteApi.me(wfhDate), [wfhDate, wfhOpen], { enabled: wfhOpen && !!wfhDate });
  const wfhNote = usageNote(wfhRule.data);
  const [camera, setCamera] = useState(null);
  const [viewPhoto, setViewPhoto] = useState(null);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(id);
  }, []);

  const firstName = (user?.name ?? '').trim().split(/\s+/)[0] ?? '';
  const dateIso = today.data?.date ?? me.data?.date ?? todayNpt();

  if (!user?.employeeId) {
    return (
      <Stack gap="lg">
        <PageHeader greeting title={`${greeting()}${firstName ? `, ${firstName}` : ''}`} subtitle={fmtDateLong(dateIso)} />
        <EmptyState
          title="No employee record linked"
          hint="Your account is not linked to an employee record, so there is nothing to clock in to. Use the menu to reach the tools for your role."
        />
      </Stack>
    );
  }

  const punches = today.data?.punches ?? [];
  const last = punches[punches.length - 1];
  const nextDirection = !last || last.direction === 'out' ? 'in' : punches.length % 2 === 0 ? 'in' : 'out';
  const day = today.data?.day ?? null;
  const wfhAllowed = !!me.data?.workFromHome?.allowed;
  const wfhToday = !!me.data?.workFromHome?.approvedToday;
  // While someone is still at work, "no clock-out yet" is expected, not a problem.
  const working =
    liveStatus(day?.status, { date: dateIso, today: todayNpt(), lastOut: day?.last_out, firstIn: day?.first_in }) === 'Working';
  const visibleFlags = (day?.flags ?? []).filter(
    (f) => !(working && ['MissingOut', 'UnpairedPunch', 'DayOpen'].includes(String(f.kind))),
  );
  const clockedIn = nextDirection === 'out';
  const firstIn = punches.find((p) => p.direction === 'in' && !p.superseded);
  const worked = clockedIn ? workedFromPunches(punches, now) : (day?.worked_min ?? workedFromPunches(punches, now));
  const shift = day?.shift_id ? shifts.data?.shifts.find((s) => s.id === day.shift_id) : undefined;

  const doPunch = async (direction, why, photo) => {
    // No connection: keep the tap on this device; it goes to the manager as a correction once back online.
    const saveOffline = () => {
      if (!user) return;
      queueOfflinePunch(user.id, direction);
      setCamera(null);
      setReasonOpen(null);
      toast.info(
        `Saved on this device at ${fmtTime(new Date().toISOString())}. When you are back online it is sent to your manager as a missed ${direction === 'in' ? 'clock-in' : 'clock-out'} to approve.`,
        "You're offline",
      );
    };
    if (typeof navigator !== 'undefined' && !navigator.onLine) {
      saveOffline();
      return;
    }
    setBusy(true);
    // One idempotency key per attempted punch; reused only when retrying the same direction so a failed IN never swallows a later OUT.
    // Kept for this tab only (sessionStorage), so it does not stay behind on a shared computer.
    let key = crypto.randomUUID();
    try {
      const saved = JSON.parse(sessionStorage.getItem('empora.punchKey') ?? 'null');
      if (saved && saved.direction === direction) key = saved.key;
      sessionStorage.setItem('empora.punchKey', JSON.stringify({ key, direction }));
    } catch {
      /* storage unavailable: the key still covers this attempt */
    }
    try {
      const pos = await getPosition();
      const res = await punchApi.create({
        direction,
        clientTime: new Date().toISOString(),
        idempotencyKey: key,
        source: punchSource(),
        ...(pos.lat !== undefined ? { lat: pos.lat, lng: pos.lng, accuracyM: pos.accuracyM } : {}),
        ...(why ? { reason: why } : {}),
        ...(photo ? { selfie: photo } : {}),
      });
      sessionStorage.removeItem('empora.punchKey');
      if (res.duplicate)
        toast.info(`Already recorded: ${directionLabel(res.punch.direction).toLowerCase()} at ${fmtTime(res.punch.punched_at)}.`);
      else toast.ok(res.message ?? `${directionLabel(direction)} at ${fmtTime(res.punch.punched_at)}.`);
      if (pos.denied) toast.info('Location was not available, so this was recorded without it.');
      setReasonOpen(null);
      setReason('');
      setCamera(null);
      setJustDone(res.punch?.direction ?? direction);
      await Promise.all([today.reload(), me.reload(), monthDays.reload()]);
    } catch (e) {
      if (isOfflineError(e)) {
        sessionStorage.removeItem('empora.punchKey');
        saveOffline();
        return;
      }
      // Clocking in from home needs a photo: open the camera and retry with it.
      if (e instanceof ApiError && e.status === 400 && e.details?.code === 'photo_required') {
        setReasonOpen(null);
        setCamera({ direction, ...(why ? { reason: why } : {}) });
        if (!camera) toast.info('You are clocking in from home, so a quick photo is needed.');
      } else if (e instanceof ApiError && e.status === 400 && /reason/i.test(e.message)) {
        setReasonOpen({ direction, message: e.message });
      } else if (e instanceof ApiError && e.status === 409 && e.details?.code === 'late_blocked') {
        setLateBlocked(e.message);
      } else toast.err(e, direction === 'in' ? 'Clock-in not saved' : 'Clock-out not saved');
    } finally {
      setBusy(false);
    }
  };

  const stateLine = clockedIn
    ? `Clocked in at ${fmtTime(last?.punched_at)}`
    : last
      ? `Clocked out at ${fmtTime(last.punched_at)}`
      : 'Not clocked in yet';
  const stateTone = clockedIn ? 'var(--hj-ok)' : last ? 'var(--hj-idle)' : 'var(--hj-warn)';
  const shiftLine = `${
    shift ? `${shift.name_en || shift.code} shift, ${shift.start.slice(0, 5)} to ${shift.end.slice(0, 5)}` : 'No shift assigned for today'
  }${firstIn && punches.length > 1 ? `. First clock-in ${fmtTime(firstIn.punched_at)}` : ''}`;
  // Working from home, the main button takes the photo first; the office clock-in without one stays beside it.
  const fromHome = nextDirection === 'in' && (wfhAllowed || wfhToday);
  const action = fromHome
    ? { label: 'Clock in from home', icon: IconCamera, onClick: () => setCamera({ direction: 'in' }) }
    : nextDirection === 'in'
      ? { label: 'Clock in', icon: IconLogin2, onClick: () => doPunch('in') }
      : { label: 'Clock out', icon: IconLogout2, onClick: () => doPunch('out') };

  const by = m?.byStatus ?? {};
  // My attendance opens on this month's calendar with the days behind the number highlighted (its `show` filter).
  const monthLink = canOpen('/me/attendance') ? '/me/attendance' : null;
  // A zero has no days behind it, so it stays static.
  const monthOpens = (n, show) => (monthLink && Number(n) > 0 ? { to: `${monthLink}?show=${show}` } : {});
  const presentDays = (by.Present ?? 0) + (by.WFH ?? 0) + (by.HalfDay ?? 0);
  const hm = (n) => minutesToHm(Math.max(0, Math.round(n)));
  const monthStats = m
    ? [
        {
          key: 'present',
          label: 'Present days',
          value: presentDays,
          help: 'Days this month you were present, worked from home or worked a half day.',
          ...monthOpens(presentDays, 'present'),
        },
        {
          key: 'late',
          label: 'Late',
          value: m.lateMin,
          format: hm,
          help: 'Time you clocked in after your shift start and grace time, added up over this month.',
          ...monthOpens(m.lateMin, 'late'),
          ...(m.lateMin > 0 ? { tone: 'warn' } : {}),
        },
        {
          key: 'ot',
          label: 'Overtime',
          value: m.otMin,
          format: hm,
          help: 'Overtime worked beyond your shift this month, as recorded by attendance (before approval).',
          ...monthOpens(m.otMin, 'ot'),
        },
        {
          key: 'absent',
          label: 'Absent days',
          value: by.Absent ?? 0,
          help: 'Working days this month with no attendance and no approved leave.',
          ...monthOpens(by.Absent, 'absent'),
          ...((by.Absent ?? 0) > 0 ? { tone: 'bad' } : {}),
        },
      ]
    : [];

  return (
    <Stack gap="xl">
      <PageHeader
        greeting
        title={`${greeting()}, ${firstName || 'there'}`}
        subtitle={fmtDateLong(dateIso)}
        actions={
          <>
            {!wfhAllowed ? (
              <Button
                variant="default"
                leftSection={<IconHome size={16} stroke={1.6} />}
                onClick={() => {
                  setWfhDate(todayNpt());
                  setWfhReason('');
                  setWfhOpen(true);
                }}
              >
                Work from home
              </Button>
            ) : null}
            <Button component={Link} to="/me/attendance?correct=1" variant="default" leftSection={<IconClockEdit size={16} stroke={1.6} />}>
              Request correction
            </Button>
          </>
        }
      />
      {wfhAllowed || wfhToday ? (
        <Group gap={8} wrap="nowrap" mt={-12} px={2}>
          <IconHome size={16} stroke={1.6} color="var(--hj-info)" />
          <Text size="sm" c="dimmed">
            {wfhAllowed
              ? 'You can clock in from home. Your clock-ins away from the office are marked Remote.'
              : 'Your work-from-home day is approved. Clock in from wherever you are.'}
          </Text>
        </Group>
      ) : null}

      {/* The day first, so the clock-in button is near the top on a phone, well above the tab bar. */}
      <Grid gap="lg">
        <Grid.Col span={MAIN}>
          <ClockHero
            ready={!!today.data || !!today.error}
            state={{ line: stateLine, tone: stateTone }}
            badge={
              // While someone is at work the state line already says "Clocked in" and lateness is listed below it, so
              // the day's status would only repeat them.
              day && !(working && (!day.late_min || visibleFlags.some((f) => f.kind === 'Late'))) ? (
                <StatusBadge
                  status={liveStatus(day.status, { date: dateIso, today: todayNpt(), lastOut: day.last_out, firstIn: day.first_in })}
                  late={day.late_min}
                />
              ) : null
            }
            worked={worked}
            goal={dayGoal(shift)}
            clockedIn={clockedIn}
            shiftLine={shiftLine}
            flags={visibleFlags.map(describeFlag)}
            action={action}
            secondary={
              fromHome ? (
                <Button
                  variant="subtle"
                  color="gray"
                  size="sm"
                  classNames={{ root: 'hj-home-wrap', label: 'hj-home-wrap-label' }}
                  disabled={busy}
                  onClick={() => doPunch('in')}
                  leftSection={<IconLogin2 size={16} stroke={1.6} />}
                >
                  At the office? Clock in without a photo
                </Button>
              ) : null
            }
            busy={busy}
            done={justDone}
          />
        </Grid.Col>
        <Grid.Col span={SIDE}>
          <TodayCard punches={punches} loading={!today.data && !today.error} onViewPhoto={setViewPhoto}>
            <IfFeature feature="time">
              <HomeTimer />
            </IfFeature>
          </TodayCard>
        </Grid.Col>
      </Grid>

      <RelationsHomeCard />
      <IfFeature feature="lifecycle">
        <MyChecklistCard />
      </IfFeature>
      <IfFeature feature="field">
        <HomeFieldCard key={punches.length} onChange={() => void today.reload()} />
      </IfFeature>

      {me.data ? (
        <Grid gap="lg">
          {m ? (
            <Grid.Col span={MONTH}>
              <MonthCalendar
                month={m}
                days={monthDays.data?.days ?? null}
                today={todayNpt()}
                stats={monthStats}
                attendanceLink={monthLink}
              />
            </Grid.Col>
          ) : null}
          <Grid.Col span={m ? MONTH_SIDE : 12}>
            <Stack gap="lg">
              <Paper withBorder component="section" aria-labelledby={leaveTitle} className="hj-home-card">
                <div className="hj-home-head">
                  <h2 id={leaveTitle} className="hj-home-title">
                    Time off balance
                  </h2>
                  <Anchor component={Link} to="/me/leave?request=true" size="sm">
                    Request time off
                  </Anchor>
                </div>
                {me.data.leaveBalances.length === 0 ? (
                  <EmptyState compact title="No balances yet" hint="Balances appear once HR sets up your leave policy." />
                ) : (
                  <LeaveRings balances={me.data.leaveBalances} />
                )}
              </Paper>
              <Paper withBorder component="section" aria-labelledby={pendingTitle} className="hj-home-card">
                <div className="hj-home-head">
                  <h2 id={pendingTitle} className="hj-home-title">
                    Pending requests
                  </h2>
                </div>
                {me.data.pendingRequests.length === 0 ? (
                  <EmptyState compact title="Nothing waiting" hint="Requests you send for approval show here until they are decided." />
                ) : (
                  <ul className="hj-home-list">
                    {me.data.pendingRequests.map((r) => (
                      <li key={`${r.kind}-${r.id}`}>
                        <div style={{ minWidth: 0 }}>
                          <Text size="sm" fw={500}>
                            {describeRequest(r).title}
                          </Text>
                          {r.detail ? (
                            <Text size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
                              {describeRequest(r).detail}
                            </Text>
                          ) : null}
                        </div>
                        <Text size="xs" c="dimmed" style={{ flex: 'none' }}>
                          {relativeTime(r.created_at)}
                        </Text>
                      </li>
                    ))}
                  </ul>
                )}
              </Paper>
            </Stack>
          </Grid.Col>
        </Grid>
      ) : me.loading ? (
        <Grid gap="lg" aria-hidden>
          <Grid.Col span={MONTH}>
            <Skeleton height={440} radius="lg" />
          </Grid.Col>
          <Grid.Col span={MONTH_SIDE}>
            <Skeleton height={440} radius="lg" />
          </Grid.Col>
        </Grid>
      ) : null}

      <SelfServiceCards />
      <IfFeature feature="tasks">
        <MyTodoCard />
      </IfFeature>
      <WhosOutCard />
      <HomeCompanyCard />
      <LateClockInModal message={lateBlocked} onClose={() => setLateBlocked(null)} />

      <Modal opened={!!reasonOpen} onClose={() => setReasonOpen(null)} title="You're outside your work location" centered>
        <Stack>
          <Text size="sm">{reasonOpen?.message}</Text>
          <Textarea
            label={t('reason')}
            description="Your manager sees this with the record."
            value={reason}
            onChange={(e) => setReason(e.currentTarget.value)}
            autosize
            minRows={2}
            required
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setReasonOpen(null)}>
              Cancel
            </Button>
            <Button disabled={!reason.trim()} loading={busy} onClick={() => reasonOpen && doPunch(reasonOpen.direction, reason)}>
              {reasonOpen?.direction === 'out' ? 'Clock out' : 'Clock in'}
            </Button>
          </Group>
        </Stack>
      </Modal>
      <CameraCapture
        opened={!!camera}
        onClose={() => setCamera(null)}
        busy={busy}
        title={camera?.direction === 'out' ? 'Clock out from home' : 'Clock in from home'}
        confirmLabel={camera?.direction === 'out' ? 'Clock out' : 'Clock in'}
        onConfirm={(photo) => {
          if (camera) void doPunch(camera.direction, camera.reason, photo);
        }}
      />
      <Modal
        opened={!!viewPhoto}
        onClose={() => setViewPhoto(null)}
        title={viewPhoto ? `Clock-in photo, ${fmtTime(viewPhoto.at)}` : ''}
        centered
        radius="lg"
      >
        {viewPhoto ? (
          <img src={punchApi.photoUrl(viewPhoto.id)} alt="Clock-in photo" style={{ width: '100%', borderRadius: 12, display: 'block' }} />
        ) : null}
      </Modal>
      <Modal opened={wfhOpen} onClose={() => setWfhOpen(false)} title="Work from home" centered>
        <Stack>
          <Text size="sm" c="dimmed">
            Ask your manager to approve a day at home. Once approved you can clock in from home that day, and the day counts as worked.
          </Text>
          <DateField label="Day" value={wfhDate} onChange={setWfhDate} minDate={todayNpt()} maxDate={addDays(todayNpt(), 60)} required />
          {wfhNote ? (
            <Text size="sm" c={wfhRule.data?.defaultDay ? undefined : 'dimmed'}>
              {wfhNote}
            </Text>
          ) : null}
          <Textarea
            label="Reason"
            placeholder="For example: waiting for a delivery, feeling unwell but able to work"
            value={wfhReason}
            onChange={(e) => setWfhReason(e.currentTarget.value)}
            minRows={2}
            autosize
            required
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setWfhOpen(false)}>
              Cancel
            </Button>
            <Button
              loading={wfhBusy}
              disabled={!wfhDate || wfhReason.trim().length < 3 || !!wfhRule.data?.defaultDay}
              onClick={async () => {
                setWfhBusy(true);
                try {
                  await regApi.create({ localDate: wfhDate, kind: 'wfh', reason: wfhReason.trim() });
                  toast.ok('Request sent to your manager.');
                  setWfhOpen(false);
                  await me.reload();
                } catch (e) {
                  toast.err(e);
                } finally {
                  setWfhBusy(false);
                }
              }}
            >
              Send request
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
