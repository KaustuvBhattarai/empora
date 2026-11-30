import {
  Alert,
  Button,
  Group,
  Modal,
  NumberInput,
  ScrollArea,
  SegmentedControl,
  Select,
  Stack,
  Switch,
  Table,
  Text,
  TextInput,
} from '@mantine/core';
import { IconAlertTriangle, IconArrowBackUp, IconCalculator, IconCalendar, IconDownload, IconLock, IconSend } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { settings as settingsApi } from '../../api';
import { attendanceTools } from '../../api/attendanceTools';
import { BsMonthPicker, DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { SectionTitle } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { breakdownText, days, lineStatus, minutes } from '../../lib/attendanceRules';
import { bsMonthLabel, fmtAd, fmtDateShort, relativeTime } from '../../lib/format';
import { gridRows, isWholeMonth, periodProblem } from '../../lib/penaltyGrid';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

// Rigo's Direct Cut-Off report columns (the line's breakdown).
const CUTOFF_COLUMNS = [
  { key: 'lateCheckIns', header: 'Late check-ins' },
  { key: 'veryLateCheckIns', header: 'Very late check-ins (C/O)' },
  { key: 'earlyCheckOuts', header: 'Early check-out', out: true },
  { key: 'veryEarlyCheckOuts', header: 'Very early check-out (C/O)', out: true },
  { key: 'slabDays', header: 'Penalty slab', render: (b) => (b.slabReached ? `${Number(b.slabDays)} (${b.slabReached}+ days)` : '0') },
  { key: 'cutoffInDays', header: 'Penalty days cut-off check-in', render: (b) => Number(b.cutoffInDays ?? 0) },
  { key: 'cutoffOutDays', header: 'Penalty days cut-off check-out', out: true, render: (b) => Number(b.cutoffOutDays ?? 0) },
  { key: 'incompleteDays', header: 'Penalty days for incomplete attendance', render: (b) => Number(b.incompleteDays ?? 0) },
];

/** Each day's minutes late in and early out, as Rigo's report shows them. */
function DayGrid({ line, dates, onClose }) {
  const byDate = Object.fromEntries((line?.days ?? []).map((d) => [d.date, d]));
  const shown = (dates ?? []).filter((d) => byDate[d.date]);
  return (
    <Modal opened={!!line} onClose={onClose} centered size="min(760px, 94vw)" title={<Text fw={600}>{line?.name}: day by day</Text>}>
      {line ? (
        <Stack gap="sm">
          <Text size="sm" c="dimmed">
            Minutes late at check-in and early at check-out on each counted working day
            {line.graceIn || line.graceOut ? `, with ${line.graceIn} and ${line.graceOut} minutes of monthly grace` : ''}.
          </Text>
          <ScrollArea type="auto">
            <Table withTableBorder withColumnBorders striped fz="sm" miw={shown.length * 44 + 80}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th />
                  {shown.map((d) => (
                    <Table.Th key={d.date} ta="right" title={fmtAd(d.date)}>
                      {d.bsDay}
                    </Table.Th>
                  ))}
                  <Table.Th ta="right">Total</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {[
                  ['In', 'in', line.totalLate],
                  ['Out', 'out', line.totalEarly],
                ].map(([label, key, total]) => (
                  <Table.Tr key={key}>
                    <Table.Th>{label}</Table.Th>
                    {shown.map((d) => (
                      <Table.Td key={d.date} ta="right" className="num">
                        {byDate[d.date][key] || ''}
                      </Table.Td>
                    ))}
                    <Table.Td ta="right" className="num" fw={600}>
                      {total}
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </ScrollArea>
          {!shown.length ? (
            <Text size="sm" c="dimmed">
              No working day with a check-in was counted this month.
            </Text>
          ) : null}
        </Stack>
      ) : null}
    </Modal>
  );
}

/**
 * The whole period day by day, as Rigo's report: two rows a person (In: minutes late at check-in, Out: minutes early at
 * check-out), a column per date, the cut-off days marked C/O. A click on a name opens Edit total.
 */
function PeriodGrid({ lines, dates, onPick }) {
  const rows = gridRows(lines, dates);
  if (!rows.length)
    return (
      <Text size="sm" c="dimmed">
        Nobody to show.
      </Text>
    );
  return (
    <ScrollArea type="auto">
      <Table withTableBorder withColumnBorders fz="xs" miw={(dates?.length ?? 0) * 40 + 260} verticalSpacing={4}>
        <Table.Thead>
          <Table.Tr>
            <Table.Th style={{ position: 'sticky', left: 0, background: 'var(--mantine-color-body)', zIndex: 1 }}>Name</Table.Th>
            <Table.Th>Type</Table.Th>
            {(dates ?? []).map((d) => (
              <Table.Th key={d.date} ta="right" title={fmtAd(d.date)}>
                {d.bsDay}
              </Table.Th>
            ))}
            <Table.Th ta="right">Total</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {rows.map((r) => (
            <Table.Tr key={r.key}>
              {r.first ? (
                <Table.Td
                  rowSpan={2}
                  style={{
                    position: 'sticky',
                    left: 0,
                    background: 'var(--mantine-color-body)',
                    zIndex: 1,
                    cursor: onPick ? 'pointer' : undefined,
                  }}
                  onClick={onPick ? () => onPick(r.employeeId) : undefined}
                >
                  <Text size="xs" fw={500}>
                    {r.name}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {r.empCode}
                  </Text>
                </Table.Td>
              ) : null}
              <Table.Td c="dimmed">{r.type}</Table.Td>
              {r.cells.map((c, i) => (
                <Table.Td key={dates[i].date} ta="right" className="num" fw={c.cut ? 600 : undefined} title={c.cut ? 'Cut-off' : undefined}>
                  {c.text}
                  {c.cut ? ' C/O' : ''}
                </Table.Td>
              ))}
              <Table.Td ta="right" className="num" fw={600}>
                {r.total}
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </ScrollArea>
  );
}

/** The period a calculation counts for the payroll month: its BS month, or custom dates (Rigo's cut-off periods). */
function PeriodDialog({ opened, period, onClose, onUse }) {
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  useEffect(() => {
    if (opened && period) {
      setFrom(period.from);
      setTo(period.to);
    }
  }, [opened, period]);
  const problem = periodProblem(from, to);
  return (
    <Modal opened={opened} onClose={onClose} centered title={<Text fw={600}>Period</Text>}>
      <Stack>
        <Text size="sm" c="dimmed">
          The days this calculation counts. The penalty days still go to this month&apos;s payroll. A day can belong to one period only.
        </Text>
        <DateField label="From" value={from} onChange={(v) => setFrom(v ?? '')} required />
        <DateField label="To" value={to} onChange={(v) => setTo(v ?? '')} required />
        {problem && from && to ? (
          <Text size="sm" c="red">
            {problem}
          </Text>
        ) : null}
        <Group justify="space-between">
          <Button variant="subtle" color="gray" onClick={() => onUse({ from: period.monthStart, to: period.monthEnd })}>
            Use the whole month
          </Button>
          <Group gap="xs">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button disabled={!!problem} onClick={() => onUse({ from, to })}>
              Calculate this period
            </Button>
          </Group>
        </Group>
      </Stack>
    </Modal>
  );
}

/** Rigo "Edit total penalty days": a new total with a note, or the calculated one put back. */
function EditTotal({ line, onClose, onSaved }) {
  const [value, setValue] = useState(0);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (line) {
      setValue(line.overrideDays ?? line.calculatedDays);
      setNote(line.overrideNote ?? '');
    }
  }, [line]);
  const save = async (days_) => {
    setBusy(true);
    try {
      await attendanceTools.editPenaltyLine(line.id, days_, days_ === null ? undefined : note.trim());
      toast.ok(days_ === null ? 'The calculated total is back.' : 'Total penalty days changed.');
      onSaved();
      onClose();
    } catch (e) {
      toast.err(e, 'Not changed');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!line} onClose={onClose} centered title={<Text fw={600}>Edit total penalty days: {line?.name}</Text>}>
      {line ? (
        <Stack>
          <Text size="sm">
            Calculated: {days(line.calculatedDays)}
            {breakdownText(line.style, line.breakdown) ? ` (${breakdownText(line.style, line.breakdown)})` : ''}.
          </Text>
          <NumberInput
            label="Total penalty days"
            min={0}
            max={31}
            step={0.25}
            decimalScale={2}
            value={value}
            onChange={(v) => setValue(Number(v) || 0)}
            data-autofocus
          />
          <TextInput
            label="Note"
            required
            description="Why the total changes. Kept with the penalty and in the audit log."
            value={note}
            onChange={(e) => setNote(e.currentTarget.value)}
          />
          <Group justify="space-between">
            {line.overrideDays !== null ? (
              <Button variant="subtle" color="gray" disabled={busy} onClick={() => void save(null)}>
                Put back the calculated total
              </Button>
            ) : (
              <span />
            )}
            <Group gap="xs">
              <Button variant="default" onClick={onClose}>
                Cancel
              </Button>
              <Button
                loading={busy}
                disabled={note.trim().length < 3 || value * 4 !== Math.round(value * 4)}
                onClick={() => void save(value)}
              >
                Save
              </Button>
            </Group>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}

/**
 * The stored late penalty calculation of the Progressive and Direct Cut-Off policies (AT-3), as Rigo's Late Attendance
 * Penalty: Run calculation (or Recalculate) for the month, review each person, Edit total penalty days, then Send to
 * Payroll. The pay run takes the sent days from every income head pro rata.
 */
export function LatePenaltyCalculation({ month, setMonth, enabled }) {
  const [onlyPenalty, setOnlyPenalty] = useState(false);
  const [branch, setBranch] = useState(null);
  const branches = useQuery(() => settingsApi.branches(), []);
  const filters = { ...(onlyPenalty ? { onlyWithPenalty: true } : {}), ...(branch ? { branchId: branch } : {}) };
  const report = useQuery(
    () => attendanceTools.penaltyReport({ bsYear: month.year, bsMonth: month.month, ...filters }),
    [month.year, month.month, onlyPenalty, branch],
  );
  const [busy, setBusy] = useState('');
  const [confirmSend, setConfirmSend] = useState(false);
  const [selected, setSelected] = useState(new Set());
  const [grid, setGrid] = useState(null);
  const [edit, setEdit] = useState(null);
  const [reverse, setReverse] = useState(null);
  const [reason, setReason] = useState('');
  const [view, setView] = useState('summary');
  const [periodOpen, setPeriodOpen] = useState(false);
  useEffect(() => setSelected(new Set()), [month.year, month.month]);

  const d = report.data;
  const run = d?.run;
  const locked = !!d?.locked;
  const style = d?.style;
  const lines = (d?.lines ?? []).map((l) => ({ ...l, style }));
  const totals = d?.totals ?? { people: 0, withPenalty: 0, notSent: 0, sent: 0, penaltyDays: 0 };
  const sendable = lines.filter((l) => l.status !== 'sent');
  const usesOut = !!run?.rule?.checkOut?.enabled;
  const period = d?.period;
  const custom = period && !isWholeMonth(period);

  const calculate = async (range) => {
    setBusy('calc');
    try {
      const r = await attendanceTools.calculatePenalties(month.year, month.month, range);
      toast.ok(`Calculated till ${fmtAd(r.calculatedTill)} for ${r.lines} people${r.sent ? `; ${r.sent} already sent were kept` : ''}.`);
      setPeriodOpen(false);
      await report.reload();
    } catch (e) {
      toast.err(e, 'Not calculated');
    } finally {
      setBusy('');
    }
  };
  const send = async () => {
    setBusy('send');
    try {
      const ids = selected.size ? [...selected] : undefined;
      const r = await attendanceTools.applyPenalties(month.year, month.month, ids);
      toast.ok(
        `${r.sent} ${r.sent === 1 ? 'person' : 'people'} sent to payroll with ${days(r.penaltyDays)} in all${r.skipped ? `; ${r.skipped} skipped` : ''}.`,
        'Sent to payroll',
      );
      setSelected(new Set());
      await report.reload();
    } catch (e) {
      toast.err(e, 'Not sent');
    } finally {
      setBusy('');
      setConfirmSend(false);
    }
  };

  return (
    <Stack gap="md">
      <SectionTitle
        hint={
          run
            ? `${run.styleName}. ${custom ? `Period ${fmtDateShort(period.from)} to ${fmtDateShort(period.to)}. ` : ''}Calculated till ${fmtAd(run.calculatedTill)}${run.calculatedBy ? ` by ${run.calculatedBy}` : ''}${run.calculatedAt ? `, ${relativeTime(run.calculatedAt)}` : ''}${run.sentAt ? `. Last sent to payroll ${relativeTime(run.sentAt)}` : ''}.`
            : 'Run the calculation for the month, review each person, then send the penalty days to payroll. The pay run takes them from every income head pro rata.'
        }
        actions={
          <Group gap="xs" align="flex-end">
            <BsMonthPicker value={month} onChange={setMonth} />
            <Button
              variant="default"
              leftSection={<IconCalendar size={16} stroke={1.6} />}
              disabled={!enabled || locked || !period}
              onClick={() => setPeriodOpen(true)}
            >
              {custom ? 'Custom period' : 'Period'}
            </Button>
            <Button
              variant="default"
              leftSection={<IconCalculator size={16} stroke={1.6} />}
              disabled={!enabled || locked}
              loading={busy === 'calc'}
              onClick={() => void calculate()}
            >
              {run ? 'Recalculate' : 'Run calculation'}
            </Button>
            <Button
              leftSection={<IconSend size={16} stroke={1.6} />}
              disabled={!enabled || locked || !run || !sendable.length}
              loading={busy === 'send'}
              onClick={() => setConfirmSend(true)}
            >
              {selected.size ? `Send ${selected.size} to payroll` : 'Send to payroll'}
            </Button>
            <Button
              variant="subtle"
              leftSection={<IconDownload size={16} stroke={1.6} />}
              disabled={!run}
              onClick={() =>
                attendanceTools.penaltyCsv({ bsYear: month.year, bsMonth: month.month, ...filters }).catch((e) => toast.err(e))
              }
            >
              Export
            </Button>
          </Group>
        }
      >
        Late attendance penalty, {bsMonthLabel(month.year, month.month)}
      </SectionTitle>
      {!enabled ? (
        <Alert variant="light" color="gray" icon={<IconAlertTriangle size={16} stroke={1.6} />}>
          The late penalty is off. Switch it on above to calculate penalty days.
        </Alert>
      ) : null}
      {locked ? (
        <Alert variant="light" color="gray" icon={<IconLock size={16} stroke={1.6} />}>
          This month&apos;s payroll is locked; penalties can no longer be calculated, edited, sent or reversed.
        </Alert>
      ) : null}
      <StatStrip
        stats={[
          { key: 'people', label: 'People', value: totals.people, help: 'People with a counted working day this month.' },
          { key: 'with', label: 'With penalty', value: totals.withPenalty, help: 'People whose total penalty days are above 0.' },
          {
            key: 'notSent',
            label: 'Not sent',
            value: totals.notSent,
            help: 'Penalty days calculated but not sent to payroll yet. The pay run warns about them.',
            ...(totals.notSent ? { tone: 'warn' } : {}),
          },
          { key: 'sent', label: 'Sent', value: totals.sent, help: 'People whose penalty days were sent to payroll.' },
          { key: 'days', label: 'Penalty days', value: totals.penaltyDays, help: 'Total penalty days of the people shown.' },
        ]}
      />
      <Group gap="md" align="flex-end">
        <SegmentedControl
          value={view}
          onChange={setView}
          data={[
            { value: 'summary', label: 'Summary' },
            { value: 'days', label: 'Day by day' },
          ]}
          aria-label="View"
        />
        <Select
          label="Branch"
          placeholder="All branches"
          clearable
          data={(branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
          value={branch}
          onChange={setBranch}
        />
        <Switch label="Only people with a penalty" checked={onlyPenalty} onChange={(e) => setOnlyPenalty(e.currentTarget.checked)} mb={8} />
      </Group>
      {view === 'days' ? (
        <PeriodGrid lines={lines} dates={d?.dates} onPick={locked ? null : (id) => setEdit(lines.find((l) => l.employeeId === id))} />
      ) : (
        <DataTable
          rows={lines}
          rowKey={(l) => l.employeeId}
          loading={report.loading}
          error={report.error}
          onRetry={report.reload}
          onRowClick={(l) => setGrid(l)}
          rowLabel={(l) => `Days of ${l.name}`}
          selectable={enabled && !locked && !!run}
          selected={selected}
          onSelect={(ids) => setSelected(new Set([...ids].filter((id) => sendable.some((l) => l.employeeId === id))))}
          pageSize={50}
          emptyTitle={run ? 'Nobody to show' : 'Not calculated yet'}
          emptyHint={run ? 'Nobody had a counted working day, or nobody has a penalty.' : 'Run the calculation for this month.'}
          exportCsv={{ filename: `late-penalty-${month.year}-${String(month.month).padStart(2, '0')}-summary` }}
          columns={[
            {
              key: 'emp',
              header: 'Name',
              sticky: true,
              sortValue: (l) => l.empCode,
              csv: (l) => `${l.empCode} ${l.name}`,
              render: (l) => (
                <div>
                  <Text size="sm" fw={500}>
                    {l.name}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {l.empCode}
                    {l.branch ? ` · ${l.branch}` : ''}
                  </Text>
                </div>
              ),
            },
            { key: 'present', header: 'Present days', align: 'right', sortValue: (l) => l.presentDays, render: (l) => l.presentDays },
            {
              key: 'late',
              header: 'Late in',
              align: 'right',
              sortValue: (l) => l.totalLate,
              render: (l) => (
                <Text size="sm" className="num" c={l.totalLate ? undefined : 'dimmed'}>
                  {minutes(l.totalLate) || '0'}
                </Text>
              ),
            },
            ...(usesOut
              ? [
                  {
                    key: 'early',
                    header: 'Early out',
                    align: 'right',
                    sortValue: (l) => l.totalEarly,
                    render: (l) => (
                      <Text size="sm" className="num" c={l.totalEarly ? undefined : 'dimmed'}>
                        {minutes(l.totalEarly) || '0'}
                      </Text>
                    ),
                  },
                ]
              : []),
            ...(style === 'progressive'
              ? [
                  {
                    key: 'net',
                    header: 'After monthly grace',
                    align: 'right',
                    sortValue: (l) => l.netLate + l.netEarly,
                    render: (l) => [minutes(l.netLate), usesOut ? minutes(l.netEarly) : ''].filter(Boolean).join(' / ') || '0',
                  },
                ]
              : []),
            ...(style === 'cutoff'
              ? CUTOFF_COLUMNS.filter((c) => usesOut || !c.out).map((c) => ({
                  key: c.key,
                  header: c.header,
                  align: 'right',
                  sortValue: (l) => Number(l.breakdown?.[c.key] ?? 0),
                  render: (l) => (
                    <Text size="sm" className="num" c={Number(l.breakdown?.[c.key] ?? 0) ? undefined : 'dimmed'}>
                      {c.render ? c.render(l.breakdown ?? {}) : (l.breakdown?.[c.key] ?? 0)}
                    </Text>
                  ),
                }))
              : [
                  {
                    key: 'why',
                    header: 'Penalty for',
                    render: (l) => (
                      <Text size="sm" c="dimmed">
                        {breakdownText(style, l.breakdown) || '—'}
                      </Text>
                    ),
                  },
                ]),
            { key: 'calc', header: 'Calculated', align: 'right', sortValue: (l) => l.calculatedDays, render: (l) => l.calculatedDays },
            {
              key: 'total',
              header: 'Total penalty days',
              align: 'right',
              sortValue: (l) => l.penaltyDays,
              render: (l) => (
                <div>
                  <Text size="sm" fw={500} className="num">
                    {l.penaltyDays}
                  </Text>
                  {l.overrideDays !== null ? (
                    <Text size="xs" c="dimmed" title={l.overrideNote ?? ''}>
                      Edited
                    </Text>
                  ) : null}
                </div>
              ),
            },
            {
              key: 'status',
              header: 'Status',
              sortValue: (l) => l.status,
              csv: (l) => lineStatus(l).label,
              render: (l) => <StatusPill tone={lineStatus(l).tone}>{lineStatus(l).label}</StatusPill>,
            },
            {
              key: 'act',
              header: '',
              render: (l) =>
                locked ? null : l.status === 'sent' ? (
                  l.penaltyId ? (
                    <Button
                      size="compact-xs"
                      variant="subtle"
                      color="gray"
                      leftSection={<IconArrowBackUp size={12} />}
                      onClick={(e) => {
                        e.stopPropagation();
                        setReverse(l);
                        setReason('');
                      }}
                    >
                      Reverse
                    </Button>
                  ) : null
                ) : (
                  <Button
                    size="compact-xs"
                    variant="subtle"
                    onClick={(e) => {
                      e.stopPropagation();
                      setEdit(l);
                    }}
                  >
                    Edit total
                  </Button>
                ),
            },
          ]}
        />
      )}
      <DayGrid line={grid} dates={d?.dates} onClose={() => setGrid(null)} />
      <PeriodDialog opened={periodOpen} period={period} onClose={() => setPeriodOpen(false)} onUse={(r) => void calculate(r)} />
      <EditTotal line={edit} onClose={() => setEdit(null)} onSaved={() => void report.reload()} />
      <ConfirmDialog
        opened={confirmSend}
        title="Send to payroll"
        color="blue"
        confirmLabel="Send to payroll"
        message={`${selected.size || sendable.length} ${(selected.size || sendable.length) === 1 ? 'person' : 'people'} of ${bsMonthLabel(month.year, month.month)} will be sent with their total penalty days. The pay run takes the days from every income head pro rata, and each person is told. A line sent can only change after it is reversed.`}
        onConfirm={() => void send()}
        onClose={() => setConfirmSend(false)}
      />
      <Modal opened={!!reverse} onClose={() => setReverse(null)} centered title={<Text fw={600}>Reverse penalty for {reverse?.name}</Text>}>
        <Stack>
          <Text size="sm">
            The penalty days are taken out of this month&apos;s pay run. The line can then be recalculated and sent again.
          </Text>
          <TextInput
            label="Reason"
            value={reason}
            onChange={(e) => setReason(e.currentTarget.value)}
            placeholder="For example: the time request was approved after sending"
            data-autofocus
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setReverse(null)}>
              Cancel
            </Button>
            <Button
              disabled={reason.trim().length < 3}
              onClick={async () => {
                try {
                  await attendanceTools.reversePenalty(reverse.penaltyId, reason.trim());
                  toast.ok('Penalty reversed.');
                  setReverse(null);
                  await report.reload();
                } catch (e) {
                  toast.err(e);
                }
              }}
            >
              Reverse penalty
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
