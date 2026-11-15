import { ActionIcon, Badge, Button, Group, Modal, Paper, Select, Skeleton, Stack, Switch, Text, TextInput, Tooltip } from '@mantine/core';
import { IconChevronLeft, IconChevronRight, IconDownload, IconPlus, IconTrash, IconUserPlus, IconUsers, IconX } from '@tabler/icons-react';
import { BS_MONTH_NAMES_EN } from '@/lib/bs-calendar';
import { useState } from 'react';
import { shifts as shiftApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { EmployeePicker } from '../../components/EmployeePicker';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, LoadingState } from '../../components/feedback';
import { PageHeader } from '../../components/PageHeader';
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
  return `${c.field}: ${String(c.from)} → ${String(c.to)}`;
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
          No official list for {year} in Hajiri
        </Text>
        <Text size="sm" c="dimmed">
          Hajiri ships a year's list only once it has been read from the Nepal Rajpatra (Ministry of Home Affairs). Lists available:{' '}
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

export default function HolidaysPage() {
  const q = useQuery(() => shiftApi.holidays(), []);
  const today = todayNpt();
  const [year, setYear] = useState(() => safeAdToBs(today)?.year ?? 2083);
  const official = useQuery(() => shiftApi.holidayDefaults(year), [year]);
  const hasList = !!official.data?.available;
  const inYear = (q.data?.holidays ?? [])
    .filter((h) => safeAdToBs(h.local_date)?.year === year)
    .sort((a, b) => a.local_date.localeCompare(b.local_date));
  const byMonth = new Map();
  for (const h of inYear) {
    const m = safeAdToBs(h.local_date).month;
    byMonth.set(m, [...(byMonth.get(m) ?? []), h]);
  }
  const months = [...byMonth.entries()].sort((a, b) => a[0] - b[0]);
  const [edit, setEdit] = useState(null);
  const [del, setDel] = useState(null);
  const [electors, setElectors] = useState(null);
  const [busy, setBusy] = useState(false);
  const [importing, setImporting] = useState(false);
  const [applying, setApplying] = useState(false);
  const save = async () => {
    if (!edit?.localDate) return;
    setBusy(true);
    try {
      const { id, ...b } = edit;
      if (id) await shiftApi.updateHoliday(id, b);
      else await shiftApi.createHoliday(b);
      toast.ok('Holiday saved. Affected days are being recalculated.');
      setEdit(null);
      await Promise.all([q.reload(), official.reload()]);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const importDefaults = async () => {
    setImporting(true);
    try {
      const r = await shiftApi.importHolidays(year);
      toast.ok(`${r.inserted} of ${r.total} public holidays for ${year} added.`);
      await Promise.all([q.reload(), official.reload()]);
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
      await Promise.all([q.reload(), official.reload()]);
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
              <Button variant="default" leftSection={<IconDownload {...ICON} />} loading={importing} onClick={importDefaults}>
                Import public holidays {year}
              </Button>
            ) : null}
            <Button
              leftSection={<IconPlus {...ICON} />}
              onClick={() => setEdit({ localDate: todayNpt(), nameEn: '', nameNe: '', genderScope: 'all', optional: false })}
            >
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
        <Text className="mono" fz={11} c="dimmed" style={SMALL_CAPS}>
          {inYear.length} {inYear.length === 1 ? 'holiday' : 'holidays'}, {inYear.filter((h) => !h.optional).length} observed by everyone
        </Text>
      </Group>
      <OfficialList
        year={year}
        q={official}
        onImport={importDefaults}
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
          {...(hasList ? { action: { label: `Import public holidays ${year}`, onClick: importDefaults } } : {})}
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
                const past = h.local_date < today;
                return (
                  <Group
                    key={h.id}
                    wrap="nowrap"
                    gap="md"
                    px="md"
                    py={10}
                    onClick={() =>
                      setEdit({
                        id: h.id,
                        localDate: h.local_date,
                        nameEn: h.name_en,
                        nameNe: h.name_ne ?? '',
                        genderScope: h.gender_scope,
                        optional: h.optional,
                      })
                    }
                    style={{ cursor: 'pointer', borderTop: i ? '1px solid var(--hj-line-soft)' : undefined, opacity: past ? 0.6 : 1 }}
                  >
                    <Stack
                      gap={0}
                      align="center"
                      w={52}
                      py={4}
                      style={{
                        borderRadius: 6,
                        border: '1px solid var(--hj-line)',
                        background: h.optional ? 'transparent' : 'rgba(220, 38, 38, 0.06)',
                        flex: 'none',
                      }}
                    >
                      <Text fz={20} fw={800} lh={1.1} className="num" c={h.optional ? 'inherit' : 'var(--hj-bad)'}>
                        {b.day}
                      </Text>
                      <Text className="mono" fz={9.5} c="dimmed" style={{ letterSpacing: '0.06em', textTransform: 'uppercase' }}>
                        {WEEKDAY[new Date(`${h.local_date}T00:00:00Z`).getUTCDay()]}
                      </Text>
                    </Stack>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <Text size="sm" fw={600} truncate>
                        {h.name_en}
                      </Text>
                      <Text size="xs" c="dimmed">
                        {fmtGregorian(h.local_date)}
                      </Text>
                    </div>
                    <Group gap={6} wrap="nowrap">
                      {h.gender_scope === 'female' ? (
                        <Badge variant="light" color="grape" size="sm">
                          Women only
                        </Badge>
                      ) : null}
                      {h.optional ? (
                        <>
                          <Badge variant="outline" color="gray" size="sm">
                            Optional
                          </Badge>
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
                        </>
                      ) : null}
                      <Tooltip label="Delete holiday">
                        <ActionIcon
                          variant="subtle"
                          color="gray"
                          aria-label={`Delete ${h.name_en}`}
                          onClick={(e) => {
                            e.stopPropagation();
                            setDel(h);
                          }}
                        >
                          <IconTrash {...ICON} />
                        </ActionIcon>
                      </Tooltip>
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
            <Switch
              label="Optional holiday"
              description="A day off only for the employees who take it (they choose it, or you record it)"
              checked={edit.optional}
              onChange={(e) => setEdit({ ...edit, optional: e.currentTarget.checked })}
            />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setEdit(null)}>
                Cancel
              </Button>
              <Button loading={busy} disabled={!edit.localDate || !edit.nameEn} onClick={save}>
                Save holiday
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>
      <ConfirmDialog
        opened={!!del}
        onClose={() => setDel(null)}
        title={`Delete ${del?.name_en ?? 'holiday'}?`}
        confirmLabel="Delete holiday"
        message="Attendance for that date is recalculated for every active employee."
        onConfirm={async () => {
          if (!del) return;
          try {
            await shiftApi.deleteHoliday(del.id);
            await Promise.all([q.reload(), official.reload()]);
          } catch (e) {
            toast.err(e);
          }
        }}
      />
      <Electors holiday={electors} onClose={() => setElectors(null)} />
    </Stack>
  );
}
