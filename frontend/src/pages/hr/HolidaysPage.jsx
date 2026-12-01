import {
  ActionIcon,
  Anchor,
  Badge,
  Button,
  Divider,
  Group,
  Modal,
  MultiSelect,
  Paper,
  Select,
  SegmentedControl,
  Skeleton,
  Stack,
  Switch,
  TagsInput,
  Text,
  Textarea,
  TextInput,
  Tooltip,
} from '@mantine/core';
import {
  IconChevronLeft,
  IconChevronRight,
  IconDownload,
  IconPlus,
  IconRestore,
  IconTrash,
  IconUserPlus,
  IconUsers,
  IconX,
} from '@tabler/icons-react';
import { BS_MONTH_NAMES_EN } from '@/lib/bs-calendar';
import { useState } from 'react';
import { shifts as shiftApi } from '../../api';
import { holidayGroups } from '../../api/weeklyOff';
import { ENGAGEMENT_LABEL, workforce } from '../../api/workforce';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { EmployeePicker } from '../../components/EmployeePicker';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, LoadingState } from '../../components/feedback';
import { PageHeader } from '../../components/PageHeader';
import { HolidayAdjustmentsPanel } from './HolidayAdjustments';
import { HolidayGroupsPanel } from './HolidayGroupsPanel';
import { WeeklyOffPanel } from './WeeklyOffPanel';
import { BsCalendarPanel } from './BsCalendarPanel';
import { dualDate, fmtGregorian, safeAdToBs, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const ICON = { size: 16, stroke: 1.6 };
const WEEKDAY = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const SMALL_CAPS = { letterSpacing: '0.08em', textTransform: 'uppercase' };

/** One field change the official list asks for, in words ("Optional → for everyone"). */
function changeText(c) {
  if (c.field === 'optional') return c.to ? 'For everyone → optional (only for those who take it)' : 'Optional → for everyone';
  if (c.field === 'gender_scope') return c.to === 'female' ? 'Everyone → women only' : 'Women only → everyone';
  if (c.field === 'applicability') return `${scopeText(c.from) || 'Everyone'} → ${scopeText(c.to) || 'everyone'}`;
  return `${c.field}: ${String(c.from)} → ${String(c.to)}`;
}

const DIMENSION_LABEL = {
  district: 'Districts',
  province: 'Provinces',
  municipality: 'Municipalities',
  employment_type: 'Employment types',
  worker_category: 'Worker categories',
  engagement_type: 'Engagement',
  gender: 'Gender',
  holiday_group: 'Holiday group',
};

/** A scope value in words: a worker category by its name (`categories`: id -> name, null until the list has loaded or
 * when it cannot be read), an engagement type by its label. */
function scopeValue(dimension, value, categories) {
  if (dimension === 'worker_category') return categories ? (categories[value] ?? 'a removed category') : 'a worker category';
  if (dimension === 'engagement_type') return ENGAGEMENT_LABEL[value] ?? value;
  return value;
}

/** Who a holiday is limited to, in words ("Districts: Kathmandu, Lalitpur; persons with disabilities"). */
function scopeText(rows, categories) {
  const by = new Map();
  for (const r of rows ?? []) {
    by.set(r.dimension, [...(by.get(r.dimension) ?? []), scopeValue(r.dimension, r.value, categories)]);
  }
  return [...by.entries()]
    .map(([d, values]) => (d === 'disability' ? 'Persons with disabilities' : `${DIMENSION_LABEL[d] ?? d}: ${values.join(', ')}`))
    .join('; ');
}

const KINDS = [
  { value: 'national_festival', label: 'National festival' },
  { value: 'national_day', label: 'National day' },
  { value: 'community', label: 'Community festival' },
  { value: 'women', label: 'Women' },
  { value: 'education', label: 'Educational institutions' },
  { value: 'regional', label: 'Regional (district or valley)' },
  { value: 'disability', label: 'Persons with disabilities' },
  { value: 'religion', label: 'One faith (optional)' },
  { value: 'extra_notice', label: 'Added by a later notice' },
  { value: 'province', label: 'Province holiday' },
  { value: 'company', label: 'Company holiday' },
];
const SOURCES = [
  { value: 'company', label: 'The company' },
  { value: 'rajpatra', label: 'Nepal Rajpatra' },
  { value: 'moha_notice', label: 'MoHA notice' },
  { value: 'cabinet', label: 'Cabinet decision' },
  { value: 'province', label: 'Province government' },
  { value: 'local_level', label: 'Local level' },
];
const SOURCE_LABEL = Object.fromEntries(
  [...SOURCES, { value: 'existing', label: 'Entered before sources were recorded' }, { value: 'group_policy', label: 'Group policy' }].map(
    (x) => [x.value, x.label],
  ),
);
const EMPLOYMENT_TYPES = [
  { value: 'regular', label: 'Regular' },
  { value: 'work_based', label: 'Work based' },
  { value: 'time_based', label: 'Time based' },
  { value: 'casual', label: 'Casual' },
  { value: 'part_time', label: 'Part time' },
];
const OFFICIAL = new Set(['rajpatra', 'moha_notice', 'cabinet', 'province', 'local_level']);

// The dimensions the edit form sets.
const FORM_DIMENSIONS = ['district', 'province', 'employment_type', 'worker_category', 'engagement_type', 'disability', 'holiday_group'];
const ENGAGEMENT_TYPES = Object.entries(ENGAGEMENT_LABEL).map(([value, label]) => ({ value, label }));

/** The edit form's fields from a holiday row (or a new one). */
function formOf(h) {
  const values = (d) => (h?.applicability ?? []).filter((r) => r.dimension === d).map((r) => r.value);
  return {
    id: h?.id,
    localDate: h?.local_date ?? todayNpt(),
    nameEn: h?.name_en ?? '',
    nameNe: h?.name_ne ?? '',
    genderScope: h?.gender_scope ?? 'all',
    optional: h?.optional ?? false,
    kind: h?.kind ?? 'company',
    source: h?.source && SOURCES.some((x) => x.value === h.source) ? h.source : 'company',
    sourceRef: h?.source_ref ?? '',
    sourceUrl: h?.source_url ?? '',
    status: h?.status === 'provisional' ? 'provisional' : 'confirmed',
    dateRule: h?.date_rule ?? 'fixed',
    countsTowardSec41: h?.counts_toward_sec41 ?? true,
    note: h?.note ?? '',
    districts: values('district'),
    provinces: values('province'),
    employmentTypes: values('employment_type'),
    workerCategories: values('worker_category'),
    engagementTypes: values('engagement_type'),
    disability: values('disability').includes('true'),
    groupId: values('holiday_group')[0] ?? null,
    to: null,
    // Dimensions the form does not edit (another module's) are kept as they are.
    otherScope: (h?.applicability ?? []).filter((r) => !FORM_DIMENSIONS.includes(r.dimension)),
  };
}

/** The API body from the edit form. */
function bodyOf(f) {
  const applicability = [
    ...f.districts.map((value) => ({ dimension: 'district', value })),
    ...f.provinces.map((value) => ({ dimension: 'province', value })),
    ...f.employmentTypes.map((value) => ({ dimension: 'employment_type', value })),
    ...f.workerCategories.map((value) => ({ dimension: 'worker_category', value })),
    ...f.engagementTypes.map((value) => ({ dimension: 'engagement_type', value })),
    ...(f.disability ? [{ dimension: 'disability', value: 'true' }] : []),
    ...f.otherScope,
  ];
  return {
    localDate: f.localDate,
    nameEn: f.nameEn,
    nameNe: f.nameNe,
    genderScope: f.genderScope,
    optional: f.optional,
    kind: f.kind,
    source: f.source,
    sourceRef: f.sourceRef || null,
    sourceUrl: f.sourceUrl || null,
    status: f.dateRule === 'tentative' ? 'provisional' : f.status,
    dateRule: f.dateRule,
    countsTowardSec41: f.countsTowardSec41,
    note: f.note || null,
    applicability,
    groupId: f.groupId ?? null,
    // A festival of several days is entered once: the last day (new holidays only).
    ...(!f.id && f.to && f.to > f.localDate ? { to: f.to } : {}),
  };
}

/**
 * The year's calendar: a draft applies to nobody until it is published (imported lists start as drafts); a
 * published one says who published it.
 */
function CalendarBar({ year, calendar, onPublish, publishing }) {
  if (!calendar) return null;
  if (calendar.status === 'published') {
    return (
      <Text size="xs" c="dimmed">
        Calendar {year} published
        {calendar.publishedAt ? ` on ${fmtGregorian(String(calendar.publishedAt).slice(0, 10))}` : ''}
        {calendar.publishedByName ? ` by ${calendar.publishedByName}` : ''}.
        {calendar.provisional ? ` ${calendar.provisional} provisional.` : ''}
      </Text>
    );
  }
  return (
    <Paper withBorder p="md" style={{ borderColor: 'var(--mantine-color-yellow-5)' }}>
      <Group justify="space-between" wrap="wrap" gap="sm">
        <div style={{ minWidth: 0 }}>
          <Group gap={6}>
            <Badge variant="light" color="yellow" size="sm">
              Draft
            </Badge>
            <Text size="sm" fw={600}>
              Calendar {year} is a draft: its {calendar.holidays} {calendar.holidays === 1 ? 'holiday applies' : 'holidays apply'} to nobody
              yet
            </Text>
          </Group>
          <Text size="xs" c="dimmed">
            Review the days against the notice, remove the ones your company does not observe, then publish. Publishing recalculates
            attendance for those days; days locked by payroll stay as they are.
          </Text>
        </div>
        <Button size="xs" loading={publishing} onClick={onPublish}>
          Publish {year}
        </Button>
      </Group>
    </Paper>
  );
}

/**
 * The official list for the year shown (holiday_catalog.py on the server): what it would add, the corrections it asks
 * of holidays imported from an earlier list, and the days that wait for a MoHA notice (never given a guessed date).
 */
function OfficialList({ year, q, onImport, importing, onApply, applying }) {
  const d = q.data;
  if (q.error) return <ErrorState error={q.error} title="Could not load the official list" onRetry={q.reload} compact />;
  if (!d) return null;
  if (!d.available) {
    return (
      <Paper withBorder p="md">
        <Text size="sm" fw={600}>
          No official list for {year} in Empora
        </Text>
        <Text size="sm" c="dimmed">
          Empora ships a year's list only once it has been read from the Nepal Rajpatra (Ministry of Home Affairs). Lists available:{' '}
          {d.years.join(', ') || 'none'}. Add the days your company observes with Add holiday.
        </Text>
      </Paper>
    );
  }
  return (
    <Paper withBorder style={{ overflow: 'hidden' }}>
      <Group justify="space-between" px="md" py={10} wrap="wrap" style={{ background: 'var(--hj-raised)' }}>
        <div>
          <Text fw={700} size="sm">
            Official list, {year}
          </Text>
          <Text size="xs" c="dimmed">
            {d.total} days from the Nepal Rajpatra (MoHA list) and later MoHA notices.{' '}
            {d.missing ? `${d.missing} not in your holidays yet.` : 'All of them are in your holidays.'}
          </Text>
        </div>
        {d.missing ? (
          <Button size="xs" variant="default" leftSection={<IconDownload {...ICON} />} loading={importing} onClick={onImport}>
            Add {d.missing} missing {d.missing === 1 ? 'day' : 'days'}
          </Button>
        ) : null}
      </Group>
      {d.corrections.length ? (
        <Stack gap={6} px="md" py={10} style={{ borderTop: '1px solid var(--hj-line)' }}>
          <Group justify="space-between" wrap="wrap">
            <Text size="sm" fw={600}>
              {d.corrections.length} of your holidays differ from the official list
            </Text>
            <Button size="xs" loading={applying} onClick={onApply}>
              Apply {d.corrections.length === 1 ? 'correction' : 'corrections'}
            </Button>
          </Group>
          {d.corrections.map((c) => (
            <Group key={c.key} gap="xs" wrap="nowrap" align="flex-start">
              <div style={{ flex: 'none', minWidth: 110 }}>
                <Text size="sm" className="num">
                  {dualDate(c.localDate).bsLong}
                </Text>
                <Text size="xs" c="dimmed" className="num">
                  {dualDate(c.localDate).ad}
                </Text>
              </div>
              <div style={{ minWidth: 0 }}>
                <Text size="sm">
                  {c.nameEn}: {c.changes.map(changeText).join('; ')}
                </Text>
                <Text size="xs" c="dimmed">
                  {c.sourceRef}
                  {c.note ? `. ${c.note}` : ''}
                </Text>
              </div>
            </Group>
          ))}
          <Text size="xs" c="dimmed">
            Attendance is recalculated for those days unless payroll has locked them; locked days stay as they are.
          </Text>
        </Stack>
      ) : null}
      {d.awaitingNotice.length ? (
        <Stack gap={4} px="md" py={10} style={{ borderTop: '1px solid var(--hj-line)' }}>
          <Group gap={6}>
            <Badge variant="outline" color="yellow" size="sm">
              Provisional
            </Badge>
            <Text size="sm" fw={600}>
              Waiting for a MoHA notice of the date
            </Text>
          </Group>
          <Text size="xs" c="dimmed">
            The notice gives these days "on the day" without a date. They are not imported until MoHA publishes it:{' '}
            {d.awaitingNotice.map((a) => `${a.nameEn} (${a.officialScope})`).join(', ')}.
          </Text>
        </Stack>
      ) : null}
    </Paper>
  );
}

/**
 * Labour Act Sec 41 (as audit 07 reads it): at least 13 paid public holidays a year including May Day, 14 for women
 * including Women's Day; the numbers come from the approved Labour Act rule, with its source and what still needs a
 * labour lawyer's confirmation. The server counts the days that apply to each employee (a draft calendar as if
 * published). `version` changes whenever the holiday list reloads.
 */
function Sec41Panel({ year, version, show }) {
  const q = useQuery(() => (show ? shiftApi.holidaySec41(year) : Promise.resolve(null)), [year, version, show]);
  const d = q.data;
  if (!show) return null;
  if (q.error) return <ErrorState error={q.error} title="Could not run the Sec 41 check" onRetry={q.reload} compact />;
  if (!d) return null;
  if (!d.rule) {
    return (
      <Text size="xs" c="dimmed">
        {d.ruleIssue === 'malformed'
          ? 'Labour Act Sec 41 check not run: the approved minimum (rule labour.public_holiday_min) cannot be read. A platform administrator should add a corrected version.'
          : 'Labour Act Sec 41 check not run: no approved minimum (rule labour.public_holiday_min) is in force. After an upgrade it waits for a platform administrator to approve it in Payroll setup, Tax & SSF rules.'}
      </Text>
    );
  }
  const flagged = d.employees.filter((r) => r.ok === false);
  const named = (codes) => codes.map((c) => d.labels?.[c] ?? c).join(', ');
  const rule =
    `at least ${d.rule.total} paid public holidays a year (${d.rule.female} for women)` +
    (d.rule.required.length ? `, including ${named(d.rule.required)}` : '') +
    (d.rule.requiredFemale.length ? `, and for women ${named(d.rule.requiredFemale)}` : '');
  const weekly = d.employees.reduce((n, r) => Math.max(n, r.onWeeklyOff), 0);
  const weeklyNote = weekly ? ` Up to ${weekly} of an employee's days fall on their weekly day off; they are counted.` : '';
  const confirm = d.rule.confirm ? (
    <Text size="xs" c="dimmed">
      Needs confirmation: {d.rule.confirm}
    </Text>
  ) : null;
  if (!flagged.length) {
    return (
      <Stack gap={2}>
        <Text size="xs" c="dimmed">
          {d.rule.citation ?? 'Labour Act Sec 41'}: all {d.summary.employees} employees get {rule}.{weeklyNote}
        </Text>
        {confirm}
      </Stack>
    );
  }
  return (
    <Paper withBorder p="md" style={{ borderColor: 'var(--mantine-color-orange-5)' }}>
      <Stack gap={6}>
        <Group gap={6} wrap="nowrap" align="flex-start">
          <Badge variant="light" color="orange" size="sm">
            Sec 41
          </Badge>
          <Text size="sm" fw={600}>
            {flagged.length} of {d.summary.employees} employees get fewer public holidays than Labour Act Sec 41 asks, or miss a required
            day
          </Text>
        </Group>
        <Text size="xs" c="dimmed">
          Sec 41 asks for {rule}. Optional days count only for those who take them; a draft calendar is checked as if published.
          {weeklyNote}
        </Text>
        {confirm}
        {flagged.slice(0, 12).map((r) => (
          <Text key={r.employeeId} size="sm">
            {r.nameEn} ({r.empCode}): {r.days} of {r.required} days
            {r.missing.length ? `; missing ${named(r.missing)}` : ''}
            {r.onWeeklyOff ? `; ${r.onWeeklyOff} on a weekly day off` : ''}
          </Text>
        ))}
        {flagged.length > 12 ? (
          <Text size="xs" c="dimmed">
            and {flagged.length - 12} more.
          </Text>
        ) : null}
      </Stack>
    </Paper>
  );
}

/** Who takes an optional holiday; HR records it for employees who do not use the app. */
function Electors({ holiday, onClose }) {
  const q = useQuery(() => (holiday ? shiftApi.holidayElectors(holiday.id) : Promise.resolve(null)), [holiday?.id]);
  const [emp, setEmp] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async (fn, done) => {
    setBusy(true);
    try {
      await fn();
      toast.ok(done);
      setEmp(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const list = q.data?.elections ?? [];
  return (
    <Modal opened={!!holiday} onClose={onClose} title={holiday ? `Who takes ${holiday.name_en}` : ''} centered>
      {holiday ? (
        <Stack>
          <Text size="sm" c="dimmed">
            An optional holiday is a day off only for the employees who take it. Employees choose it in My attendance → Optional holidays;
            you can record it here for anyone.
          </Text>
          {q.error ? (
            <ErrorState error={q.error} onRetry={q.reload} compact />
          ) : q.loading && !q.data ? (
            <LoadingState lines={2} />
          ) : list.length === 0 ? (
            <Text size="sm">Nobody takes this day yet.</Text>
          ) : (
            <Stack gap={4}>
              {list.map((e) => (
                <Group key={e.id} justify="space-between" wrap="nowrap">
                  <Text size="sm" truncate>
                    {e.nameEn} ({e.empCode})
                  </Text>
                  <Tooltip label="Remove">
                    <ActionIcon
                      variant="subtle"
                      color="gray"
                      aria-label={`Remove ${e.nameEn}`}
                      disabled={busy}
                      onClick={() => run(() => shiftApi.withdrawHolidayElection(e.id), `${e.nameEn} no longer takes this day.`)}
                    >
                      <IconX {...ICON} />
                    </ActionIcon>
                  </Tooltip>
                </Group>
              ))}
            </Stack>
          )}
          <Group align="flex-end" wrap="nowrap">
            <EmployeePicker value={emp} onChange={(v) => setEmp(v)} label="Add an employee" style={{ flex: 1 }} />
            <Button
              leftSection={<IconUserPlus {...ICON} />}
              disabled={!emp}
              loading={busy}
              onClick={() => run(() => shiftApi.electHoliday(holiday.id, emp), 'Recorded. That day is recalculated.')}
            >
              Add
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}

function HolidayCalendarView() {
  const [showCancelled, setShowCancelled] = useState(false);
  const groups = useQuery(() => holidayGroups.list().catch(() => null), []);
  const groupRows = groups.data?.groups ?? [];
  const q = useQuery(() => shiftApi.holidays(showCancelled ? { includeCancelled: true } : undefined), [showCancelled]);
  const cals = useQuery(() => shiftApi.holidayCalendars(), []);
  // Worker categories (Workforce setup) a holiday can be limited to; none set up means the field is not shown.
  const cats = useQuery(() => workforce.categories().catch(() => null), []);
  const categoryRows = cats.data?.categories ?? [];
  const categoryName = cats.data ? Object.fromEntries(categoryRows.map((c) => [c.id, c.name_en])) : null;
  const today = todayNpt();
  const [year, setYear] = useState(() => safeAdToBs(today)?.year ?? 2083);
  const official = useQuery(() => shiftApi.holidayDefaults(year), [year]);
  const calendar = (cals.data?.calendars ?? []).find((c) => c.bsYear === year) ?? null;
  const hasList = !!official.data?.available;
  const inYear = (q.data?.holidays ?? [])
    .filter((h) => safeAdToBs(h.local_date)?.year === year)
    .sort((a, b) => a.local_date.localeCompare(b.local_date));
  const live = inYear.filter((h) => h.status !== 'cancelled');
  // The days of a festival entered once are one item ("6 days"), first day first; cancelling it cancels every day.
  const items = [];
  for (const h of inYear) {
    const prev =
      h.series_id && h.status !== 'cancelled' ? items.find((x) => x.series_id === h.series_id && x.status !== 'cancelled') : null;
    if (prev) prev.lastDate = h.local_date;
    else items.push({ ...h, lastDate: h.local_date, rangeDays: h.status !== 'cancelled' ? h.series_days : 1 });
  }
  const byMonth = new Map();
  for (const h of items) {
    const m = safeAdToBs(h.local_date).month;
    byMonth.set(m, [...(byMonth.get(m) ?? []), h]);
  }
  const months = [...byMonth.entries()].sort((a, b) => a[0] - b[0]);
  const [edit, setEdit] = useState(null);
  const [del, setDel] = useState(null);
  const [reason, setReason] = useState('');
  const [electors, setElectors] = useState(null);
  const [busy, setBusy] = useState(false);
  const [importing, setImporting] = useState(false);
  // Holidays the last import held back: their AD dates are not fixed by official months yet (a projected BS month).
  const [held, setHeld] = useState(null);
  const [heldWhy, setHeldWhy] = useState('');
  const [applying, setApplying] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [confirmPublish, setConfirmPublish] = useState(false);
  const reloadAll = () => Promise.all([q.reload(), official.reload(), cals.reload()]);
  const save = async () => {
    if (!edit?.localDate) return;
    setBusy(true);
    try {
      const b = bodyOf(edit);
      if (edit.id) await shiftApi.updateHoliday(edit.id, b);
      else await shiftApi.createHoliday(b);
      toast.ok(calendar?.status === 'draft' ? 'Holiday saved in the draft.' : 'Holiday saved. Affected days are being recalculated.');
      setEdit(null);
      await reloadAll();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const restore = async (h) => {
    try {
      await shiftApi.createHoliday(bodyOf(formOf(h)));
      toast.ok(`${h.name_en} restored.`);
      await reloadAll();
    } catch (e) {
      toast.err(e);
    }
  };
  const cancelHoliday = async () => {
    if (!del) return;
    setBusy(true);
    try {
      await shiftApi.deleteHoliday(del.id, reason.trim() || undefined, del.rangeDays > 1);
      toast.ok(`${del.name_en}${del.rangeDays > 1 ? ` (${del.rangeDays} days)` : ''} cancelled. It stays in the record with the reason.`);
      setDel(null);
      setReason('');
      await reloadAll();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const publish = async () => {
    setPublishing(true);
    try {
      const r = await shiftApi.publishHolidayCalendar(year);
      toast.ok(
        `Calendar ${year} published: ${r.holidays} ${r.holidays === 1 ? 'holiday' : 'holidays'} now apply. Days not locked by payroll are being recalculated.`,
      );
      await reloadAll();
    } catch (e) {
      toast.err(e);
    } finally {
      setPublishing(false);
    }
  };
  const importDefaults = async (projectedOverride) => {
    setImporting(true);
    try {
      const r = await shiftApi.importHolidays(year, projectedOverride);
      toast.ok(
        r.calendarStatus === 'draft'
          ? `${r.inserted} of ${r.total} public holidays for ${year} added to a draft. Review them, then publish the calendar.`
          : `${r.inserted} of ${r.total} public holidays for ${year} added.`,
      );
      setHeld(r.heldProjected?.length ? { year, items: r.heldProjected } : null);
      setHeldWhy('');
      await reloadAll();
    } catch (e) {
      toast.err(e);
    } finally {
      setImporting(false);
    }
  };
  const applyCorrections = async () => {
    const keys = (official.data?.corrections ?? []).map((c) => c.key);
    if (!keys.length) return;
    setApplying(true);
    try {
      const r = await shiftApi.applyHolidayDefaults(year, keys);
      toast.ok(`${r.applied} ${r.applied === 1 ? 'holiday' : 'holidays'} corrected. Days not locked by payroll are being recalculated.`);
      await reloadAll();
    } catch (e) {
      toast.err(e);
    } finally {
      setApplying(false);
    }
  };
  return (
    <Stack gap="lg">
      <PageHeader
        title="Holidays"
        subtitle="Pick 13 paid public holidays (14 for women) from the government list (Sec 41). Red dates are observed by everyone; outlined ones are optional: a day off only for the employees who take it."
        actions={
          <>
            {hasList ? (
              <Button variant="default" leftSection={<IconDownload {...ICON} />} loading={importing} onClick={() => importDefaults()}>
                Import public holidays {year}
              </Button>
            ) : null}
            <Button leftSection={<IconPlus {...ICON} />} onClick={() => setEdit(formOf(null))}>
              Add holiday
            </Button>
          </>
        }
      />
      <Group justify="space-between" align="center">
        <Group gap={4} wrap="nowrap">
          <ActionIcon variant="default" size={34} aria-label="Previous year" onClick={() => setYear(year - 1)}>
            <IconChevronLeft {...ICON} />
          </ActionIcon>
          <Text fw={700} fz={20} w={92} ta="center" className="num" style={{ letterSpacing: '-0.02em' }}>
            {year}
          </Text>
          <ActionIcon variant="default" size={34} aria-label="Next year" onClick={() => setYear(year + 1)}>
            <IconChevronRight {...ICON} />
          </ActionIcon>
        </Group>
        <Group gap="md">
          <Switch size="xs" label="Show cancelled" checked={showCancelled} onChange={(e) => setShowCancelled(e.currentTarget.checked)} />
          <Text className="mono" fz={11} c="dimmed" style={SMALL_CAPS}>
            {live.length} {live.length === 1 ? 'holiday' : 'holidays'}, {live.filter((h) => !h.optional && !h.applicability?.length).length}{' '}
            observed by everyone
          </Text>
        </Group>
      </Group>
      <CalendarBar year={year} calendar={calendar} onPublish={() => setConfirmPublish(true)} publishing={publishing} />
      <Sec41Panel year={year} version={q.data} show={live.length > 0} />
      <HolidayAdjustmentsPanel version={q.data} />
      {held?.year === year ? (
        <Paper withBorder p="md" style={{ borderColor: 'var(--mantine-color-orange-5)' }}>
          <Stack gap={8}>
            <Text size="sm" fw={600}>
              {held.items.length} {held.items.length === 1 ? 'holiday was' : 'holidays were'} not added:{' '}
              {held.items.length === 1 ? 'its date is' : 'their dates are'} in a projected BS month
            </Text>
            <Text size="xs" c="dimmed">
              {held.items.map((h) => `${h.nameEn} (${h.bsDate}, ${h.localDate})`).join('; ')}. No official calendar fixes these AD dates
              yet. Add them anyway only if the holiday notice confirms the dates; the reason is kept in the audit log.
            </Text>
            <Group align="flex-end" wrap="nowrap">
              <Textarea
                label="Why add them now?"
                style={{ flex: 1 }}
                autosize
                minRows={1}
                maxLength={500}
                value={heldWhy}
                onChange={(e) => setHeldWhy(e.currentTarget.value)}
              />
              <Button
                variant="light"
                loading={importing}
                disabled={heldWhy.trim().length < 5}
                onClick={() => importDefaults({ reason: heldWhy.trim() })}
              >
                Add them
              </Button>
            </Group>
          </Stack>
        </Paper>
      ) : null}
      <BsCalendarPanel year={year} />
      <OfficialList
        year={year}
        q={official}
        onImport={() => importDefaults()}
        importing={importing}
        onApply={applyCorrections}
        applying={applying}
      />
      {q.error ? (
        <EmptyState title="Could not load holidays" hint={q.error} />
      ) : q.loading && !q.data ? (
        <Skeleton h={240} radius="lg" />
      ) : inYear.length === 0 ? (
        <EmptyState
          title={`No holidays for ${year} yet`}
          hint={
            hasList
              ? `Import the government list for ${year}, then remove the days your company does not observe.`
              : 'Add the days your company observes this year.'
          }
          {...(hasList ? { action: { label: `Import public holidays ${year}`, onClick: () => importDefaults() } } : {})}
        />
      ) : (
        <Stack gap="md">
          {months.map(([m, list]) => (
            <Paper key={m} withBorder style={{ overflow: 'hidden' }}>
              <Group
                justify="space-between"
                px="md"
                py={10}
                style={{ borderBottom: '1px solid var(--hj-line)', background: 'var(--hj-raised)' }}
              >
                <Text fw={700} size="sm">
                  {BS_MONTH_NAMES_EN[m - 1]} {year}
                </Text>
                <Text className="mono" fz={10.5} c="dimmed" style={SMALL_CAPS}>
                  {list.length} {list.length === 1 ? 'day' : 'days'}
                </Text>
              </Group>
              {list.map((h, i) => {
                const b = safeAdToBs(h.local_date);
                const cancelled = h.status === 'cancelled';
                // A day that is over or cancelled is drawn in the secondary colour. Not faded: faded text is hard to read.
                const quiet = h.local_date < today || cancelled;
                const scope = [
                  h.group?.name ? `Holiday group: ${h.group.name}` : '',
                  scopeText(
                    (h.applicability ?? []).filter((r) => r.dimension !== 'holiday_group'),
                    categoryName,
                  ),
                ]
                  .filter(Boolean)
                  .join('; ');
                const range = h.rangeDays > 1;
                const tagged = h.status === 'provisional' || cancelled || h.gender_scope === 'female' || h.optional;
                return (
                  <Group
                    key={h.id}
                    wrap="nowrap"
                    gap="md"
                    px="md"
                    py={10}
                    onClick={() => (cancelled || range ? undefined : setEdit(formOf(h)))}
                    style={{
                      cursor: cancelled || range ? 'default' : 'pointer',
                      borderTop: i ? '1px solid var(--hj-line-soft)' : undefined,
                    }}
                  >
                    <Stack
                      gap={0}
                      align="center"
                      w={52}
                      py={4}
                      style={{
                        borderRadius: 8,
                        border: '1px solid var(--hj-line)',
                        background: h.optional || quiet ? 'transparent' : 'color-mix(in srgb, var(--hj-danger) 7%, transparent)',
                        flex: 'none',
                      }}
                    >
                      <Text fz={20} fw={800} lh={1.1} className="num" c={quiet ? 'dimmed' : h.optional ? 'inherit' : 'var(--hj-bad)'}>
                        {b.day}
                      </Text>
                      <Text className="mono" fz={9.5} c="dimmed" style={{ letterSpacing: '0.06em', textTransform: 'uppercase' }}>
                        {WEEKDAY[new Date(`${h.local_date}T00:00:00Z`).getUTCDay()]}
                      </Text>
                    </Stack>
                    {/* The name and its notes take the room; the tags sit beside them, and under them on a narrow screen. */}
                    <div style={{ flex: 1, minWidth: 0, display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px 12px' }}>
                      <div style={{ flex: '1 1 220px', minWidth: 0, overflowWrap: 'anywhere' }}>
                        <Text size="sm" fw={600} c={quiet ? 'dimmed' : undefined} td={cancelled ? 'line-through' : undefined}>
                          {h.name_en}
                        </Text>
                        <Text size="xs" c="dimmed">
                          {range
                            ? `${h.rangeDays} days, ${fmtGregorian(h.local_date)} to ${fmtGregorian(h.lastDate)}`
                            : fmtGregorian(h.local_date)}
                          {scope ? ` · ${scope}` : ''}
                        </Text>
                        <Text size="xs" c="dimmed">
                          {cancelled ? (
                            `Cancelled${h.cancel_reason ? `: ${h.cancel_reason}` : ''}`
                          ) : h.source_url ? (
                            <Anchor href={h.source_url} target="_blank" rel="noreferrer" size="xs" onClick={(e) => e.stopPropagation()}>
                              {h.source_ref || SOURCE_LABEL[h.source]}
                            </Anchor>
                          ) : (
                            h.source_ref || SOURCE_LABEL[h.source]
                          )}
                        </Text>
                      </div>
                      {tagged ? (
                        <Group gap={10} wrap="wrap">
                          {h.status === 'provisional' ? (
                            <Tooltip label={h.date_rule === 'tentative' ? 'Expected date: waiting for the notice' : 'Not confirmed yet'}>
                              <Badge variant="outline" color="yellow" size="sm">
                                {h.date_rule === 'tentative' ? 'Expected' : 'Provisional'}
                              </Badge>
                            </Tooltip>
                          ) : null}
                          {cancelled ? (
                            <Badge variant="light" color="gray" size="sm">
                              Cancelled
                            </Badge>
                          ) : null}
                          {h.gender_scope === 'female' ? (
                            <Badge variant="light" color="grape" size="sm">
                              Women only
                            </Badge>
                          ) : null}
                          {h.optional && !cancelled ? (
                            <Badge variant="outline" color="gray" size="sm">
                              Optional
                            </Badge>
                          ) : null}
                        </Group>
                      ) : null}
                    </div>
                    <Group gap={2} wrap="nowrap" style={{ flex: 'none' }}>
                      {h.optional && !cancelled ? (
                        <Tooltip label="Who takes it">
                          <ActionIcon
                            variant="subtle"
                            color="gray"
                            aria-label={`Who takes ${h.name_en}`}
                            onClick={(e) => {
                              e.stopPropagation();
                              setElectors(h);
                            }}
                          >
                            <IconUsers {...ICON} />
                          </ActionIcon>
                        </Tooltip>
                      ) : null}
                      {cancelled ? (
                        <Tooltip label="Restore holiday">
                          <ActionIcon
                            variant="subtle"
                            color="gray"
                            aria-label={`Restore ${h.name_en}`}
                            onClick={(e) => {
                              e.stopPropagation();
                              restore(h);
                            }}
                          >
                            <IconRestore {...ICON} />
                          </ActionIcon>
                        </Tooltip>
                      ) : (
                        <Tooltip label="Cancel holiday">
                          <ActionIcon
                            variant="subtle"
                            color="gray"
                            aria-label={`Cancel ${h.name_en}`}
                            onClick={(e) => {
                              e.stopPropagation();
                              setDel(h);
                            }}
                          >
                            <IconTrash {...ICON} />
                          </ActionIcon>
                        </Tooltip>
                      )}
                    </Group>
                  </Group>
                );
              })}
            </Paper>
          ))}
        </Stack>
      )}
      <Modal opened={!!edit} onClose={() => setEdit(null)} title={edit?.id ? 'Edit holiday' : 'New holiday'} centered>
        {edit ? (
          <Stack>
            <DateField label="Date" value={edit.localDate} onChange={(d) => setEdit({ ...edit, localDate: d })} required />
            <TextInput label="Name" value={edit.nameEn} onChange={(e) => setEdit({ ...edit, nameEn: e.currentTarget.value })} required />
            <Select
              label="Applies to"
              value={edit.genderScope}
              onChange={(v) => v && setEdit({ ...edit, genderScope: v })}
              allowDeselect={false}
              data={[
                { value: 'all', label: 'Everyone' },
                { value: 'female', label: 'Women only (Teej, Jitiya)' },
              ]}
            />
            <Select
              label="Holiday group"
              description="Only people placed in the group's branches that day, or named in it, get this holiday. Empty: everyone."
              clearable
              placeholder="Everyone"
              data={groupRows.map((g) => ({ value: g.id, label: g.name }))}
              value={edit.groupId}
              onChange={(v) => setEdit({ ...edit, groupId: v })}
            />
            {!edit.id ? (
              <DateField
                label="Last day (a festival of several days)"
                description="Leave empty for a single day. One entry gives a holiday on every day from the date to this day."
                value={edit.to}
                minDate={edit.localDate}
                onChange={(d) => setEdit({ ...edit, to: d })}
              />
            ) : null}
            <Switch
              label="Optional holiday"
              description="A day off only for the employees who take it (they choose it, or you record it)"
              checked={edit.optional}
              onChange={(e) => setEdit({ ...edit, optional: e.currentTarget.checked })}
            />
            <Divider label="Who it is limited to" labelPosition="left" />
            <TagsInput
              label="Districts"
              description="Only employees at branches in these districts (set the district on each branch in Org structure)"
              value={edit.districts}
              onChange={(v) => setEdit({ ...edit, districts: v })}
              placeholder="Kathmandu, Lalitpur, Bhaktapur"
            />
            <TagsInput label="Provinces" value={edit.provinces} onChange={(v) => setEdit({ ...edit, provinces: v })} />
            <MultiSelect
              label="Employment types"
              data={EMPLOYMENT_TYPES}
              value={edit.employmentTypes}
              onChange={(v) => setEdit({ ...edit, employmentTypes: v })}
              clearable
            />
            {(categoryRows.length > 0 || edit.workerCategories.length > 0) && (
              <MultiSelect
                label="Worker categories"
                description="Only employees placed in these categories on the day (Workforce setup)"
                data={[
                  ...categoryRows.map((c) => ({
                    value: c.id,
                    label: `${c.code} · ${c.name_en}${c.active === false ? ' (inactive)' : ''}`,
                  })),
                  ...edit.workerCategories
                    .filter((id) => !categoryName?.[id])
                    .map((id) => ({ value: id, label: categoryName ? 'A removed category' : 'A worker category' })),
                ]}
                value={edit.workerCategories}
                onChange={(v) => setEdit({ ...edit, workerCategories: v })}
                clearable
              />
            )}
            <MultiSelect
              label="Engagement"
              description="Direct employees, contract labour, or both when left empty"
              data={ENGAGEMENT_TYPES}
              value={edit.engagementTypes}
              onChange={(v) => setEdit({ ...edit, engagementTypes: v })}
              clearable
            />
            <Switch
              label="Employees with disabilities only"
              checked={edit.disability}
              onChange={(e) => setEdit({ ...edit, disability: e.currentTarget.checked })}
            />
            <Divider label="Source and status" labelPosition="left" />
            <Group grow align="flex-start">
              <Select
                label="Kind"
                data={KINDS}
                value={edit.kind}
                allowDeselect={false}
                onChange={(v) => v && setEdit({ ...edit, kind: v })}
              />
              <Select
                label="Source"
                data={SOURCES}
                value={edit.source}
                allowDeselect={false}
                onChange={(v) => v && setEdit({ ...edit, source: v })}
              />
            </Group>
            <TextInput
              label="Notice or Rajpatra reference"
              required={OFFICIAL.has(edit.source)}
              placeholder="Rajpatra 75/67 2082-11-18 s.2.1(j)"
              value={edit.sourceRef}
              onChange={(e) => setEdit({ ...edit, sourceRef: e.currentTarget.value })}
            />
            <TextInput
              label="Link to the notice"
              placeholder="https://www.moha.gov.np/..."
              value={edit.sourceUrl}
              onChange={(e) => setEdit({ ...edit, sourceUrl: e.currentTarget.value })}
            />
            <Switch
              label="Expected date, waiting for the notice"
              description="The notice gives the day without a date (for example Eid). It stays provisional until you set the notified date."
              checked={edit.dateRule === 'tentative'}
              onChange={(e) => setEdit({ ...edit, dateRule: e.currentTarget.checked ? 'tentative' : 'fixed' })}
            />
            {edit.dateRule === 'fixed' ? (
              <Select
                label="Status"
                data={[
                  { value: 'confirmed', label: 'Confirmed' },
                  { value: 'provisional', label: 'Provisional (not confirmed yet)' },
                ]}
                value={edit.status}
                allowDeselect={false}
                onChange={(v) => v && setEdit({ ...edit, status: v })}
              />
            ) : null}
            <Switch
              label="Counts toward the Sec 41 minimum"
              description="Labour Act 2074 Sec 41: at least 13 paid public holidays a year (14 for women)"
              checked={edit.countsTowardSec41}
              onChange={(e) => setEdit({ ...edit, countsTowardSec41: e.currentTarget.checked })}
            />
            <Textarea
              label="Note"
              autosize
              minRows={1}
              value={edit.note}
              onChange={(e) => setEdit({ ...edit, note: e.currentTarget.value })}
            />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setEdit(null)}>
                Cancel
              </Button>
              <Button
                loading={busy}
                disabled={!edit.localDate || !edit.nameEn || (OFFICIAL.has(edit.source) && !edit.sourceRef.trim())}
                onClick={save}
              >
                Save holiday
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>
      <Modal
        opened={!!del}
        onClose={() => (busy ? undefined : setDel(null))}
        title={<Text fw={600}>Cancel {del?.name_en ?? 'holiday'}?</Text>}
        centered
      >
        <Stack>
          <Text size="sm">
            The holiday stays in the record as cancelled, with the reason. Attendance for that date is recalculated for everyone employed on
            it; days locked by payroll stay as they are.
          </Text>
          <TextInput
            label="Reason"
            placeholder="For example: moved by a MoHA notice"
            value={reason}
            onChange={(e) => setReason(e.currentTarget.value)}
          />
          <Group justify="flex-end" gap="xs">
            <Button variant="default" onClick={() => setDel(null)} disabled={busy}>
              Keep it
            </Button>
            <Button color="red" loading={busy} onClick={cancelHoliday}>
              Cancel holiday
            </Button>
          </Group>
        </Stack>
      </Modal>
      <ConfirmDialog
        opened={confirmPublish}
        onClose={() => setConfirmPublish(false)}
        title={`Publish calendar ${year}?`}
        confirmLabel={`Publish ${year}`}
        color="blue"
        message={`Its ${calendar?.holidays ?? 0} holidays start to apply. Attendance for those days is recalculated for everyone employed on them; days locked by payroll stay as they are. A published calendar is not unpublished: later changes are made holiday by holiday.`}
        onConfirm={publish}
      />
      <Electors holiday={electors} onClose={() => setElectors(null)} />
    </Stack>
  );
}

export default function HolidaysPage() {
  const [view, setView] = useState('holidays');
  return (
    <Stack gap="lg">
      <SegmentedControl
        w="fit-content"
        value={view}
        onChange={setView}
        data={[
          { value: 'holidays', label: 'Holidays' },
          { value: 'groups', label: 'Holiday groups' },
          { value: 'weekly', label: 'Weekly off' },
        ]}
      />
      {view === 'holidays' ? <HolidayCalendarView /> : view === 'groups' ? <HolidayGroupsPanel /> : <WeeklyOffPanel />}
    </Stack>
  );
}
