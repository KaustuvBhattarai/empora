import { Badge, Button, Group, SegmentedControl, Stack, Text } from '@mantine/core';
import { IconRefresh } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { attendance as attApi } from '../../api';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { addDays, fmtDateLong, minutesToHm, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const FLAG_LABEL = {
  AutoClockOut: 'Auto clock-out',
  EarlyOut: 'Early out',
  HalfDayLeave: 'Half-day leave',
  HolidayWork: 'Worked on holiday',
  Late: 'Late',
  MissingOut: 'Missing clock-out',
  OTCapExceeded: 'Over overtime cap',
  OTPreapprovalMissing: 'Overtime not pre-approved',
  UnpaidLeave: 'Unpaid leave',
  UnpaidDayOff: 'Counted as leave without pay',
  UnpairedPunch: 'Unpaired punch',
};
const flagText = (f) => `${FLAG_LABEL[f.kind] ?? f.kind}${f.minutes ? `, ${minutesToHm(f.minutes)}` : ''}`;

const FILTERS = [
  { value: 'all', label: 'All' },
  { value: 'missing', label: 'Missing clock-out' },
  { value: 'absent', label: 'Absent' },
  { value: 'late', label: 'Late' },
  { value: 'ot', label: 'Overtime flags' },
];

/**
 * Exceptions queue (plan §13.2: "Late today", "Missing OUT"). URL filters (links from dashboards and insights): `from`,
 * `to` (YYYY-MM-DD, default the last 7 days) and `filter` = all|missing|absent|late|ot. The server filters and counts,
 * so the numbers cover the whole range; each day shows its owner (the line manager, else the attendance team).
 */
export default function ExceptionsPage() {
  const today = todayNpt();
  const [f, setF] = useUrlFilters({ from: addDays(today, -7), to: today, filter: 'all' });
  const { from, to } = f;
  const filter = FILTERS.some((x) => x.value === f.filter) ? f.filter : 'all';
  const q = useQuery(() => attApi.exceptions(from, to, undefined, filter === 'all' ? undefined : filter), [from, to, filter], {
    enabled: !!from && !!to,
  });
  const [sel, setSel] = useState(new Set());
  const [busy, setBusy] = useState(false);
  useEffect(() => setSel(new Set()), [from, to, filter]);
  const rows = q.data?.exceptions ?? [];
  const counts = q.data?.counts;
  const stillIn = q.data?.stillIn ?? 0;
  const recompute = async () => {
    const picked = rows.filter((r) => sel.has(r.id));
    if (!picked.length) return;
    setBusy(true);
    try {
      const r = await attApi.recomputeDays(picked.map((x) => ({ employeeId: x.employee_id, localDate: x.local_date })));
      const n = r.recomputed + r.queued;
      toast.ok(
        r.queued
          ? `${n} days queued for recalculation; refresh in a minute to see them.`
          : `${n} ${n === 1 ? 'day' : 'days'} recalculated.${r.locked ? ` ${r.locked} locked by payroll were left as they are.` : ''}`,
      );
      setSel(new Set());
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="md">
      <PageHeader
        title="Exceptions"
        subtitle={`Days with a missing punch, an absence or an overtime flag that payroll has not locked yet. Fix the punch, then recalculate the day.${stillIn > 0 ? ` ${stillIn} people still at work today are not listed.` : ''}`}
        actions={
          <Group gap="xs" wrap="wrap" align="center">
            <DateField
              value={from}
              onChange={(v) => setF({ from: v || addDays(today, -7) })}
              w={170}
              placeholder="From"
              {...(to ? { maxDate: to } : {})}
            />
            <Text size="sm" c="dimmed">
              to
            </Text>
            <DateField
              value={to}
              onChange={(v) => setF({ to: v || today })}
              w={170}
              placeholder="To"
              {...(from ? { minDate: from } : {})}
            />
          </Group>
        }
      />
      <Group justify="space-between" wrap="wrap" gap="sm">
        <SegmentedControl
          value={filter}
          onChange={(v) => setF({ filter: v })}
          data={FILTERS.map((x) => ({ value: x.value, label: counts ? `${x.label} ${counts[x.value]}` : x.label }))}
        />
        {q.data?.truncated ? (
          <Text size="sm" c="dimmed">
            Showing the first 1,000 days; narrow the dates or pick a filter.
          </Text>
        ) : null}
      </Group>
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle={filter === 'all' ? 'No exceptions in this range' : 'Nothing matches this filter'}
        emptyHint={filter === 'all' ? 'Every day in this range calculated cleanly.' : 'Switch to All to see every exception in the range.'}
        selectable
        selected={sel}
        onSelect={setSel}
        bulkBar={
          <Button size="xs" leftSection={<IconRefresh size={14} stroke={1.8} />} loading={busy} onClick={recompute}>
            Recalculate selected
          </Button>
        }
        columns={[
          {
            key: 'emp',
            header: 'Employee',
            render: (r) => (
              <>
                <Text size="sm" fw={500}>
                  {r.name_en}
                </Text>
                <Text size="xs" c="dimmed">
                  {r.emp_code}
                </Text>
              </>
            ),
            sticky: true,
          },
          {
            key: 'date',
            header: 'Date',
            render: (r) => (
              <Text size="sm" style={{ whiteSpace: 'nowrap' }}>
                {fmtDateLong(r.local_date)}
              </Text>
            ),
          },
          { key: 'status', header: 'Status', render: (r) => <StatusBadge status={r.status} late={r.late_min} /> },
          {
            key: 'owner',
            header: 'Owner',
            hideOnMobile: true,
            render: (r) =>
              r.owner ? (
                <>
                  <Text size="sm">{r.owner.name}</Text>
                  <Text size="xs" c="dimmed">
                    {r.owner.kind === 'manager' ? 'Line manager' : 'No line manager'}
                  </Text>
                </>
              ) : null,
          },
          { key: 'worked', header: 'Worked', align: 'right', render: (r) => <span className="num">{minutesToHm(r.worked_min)}</span> },
          {
            key: 'flags',
            header: 'Flags',
            render: (r) =>
              r.flags.length ? (
                <Group gap={4}>
                  {r.flags.map((f, i) => (
                    <Badge key={i} size="sm" variant="default" fw={500}>
                      {flagText(f)}
                    </Badge>
                  ))}
                </Group>
              ) : (
                <Text size="sm" c="dimmed">
                  None
                </Text>
              ),
          },
        ]}
      />
    </Stack>
  );
}
