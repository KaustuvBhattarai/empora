import { ActionIcon, Button, Group, NumberInput, Stack, Text } from '@mantine/core';
import { IconPlus, IconTrash } from '@tabler/icons-react';
import { BsMonthPicker } from '../../../components/BsDatePicker';
import { DataTable } from '../../../components/DataTable';
import { StatusPill } from '../../../components/StatusBadge';
import { fmtMoney } from '../../../lib/format';
import { monthWiseTotal, scheduleState } from '../../../lib/loans';

/** Rigo's payment schedule: SN, period, starting balance, paid, remaining and the state as a dot and a word. */
export function ScheduleTable({ rows, loading }) {
  return (
    <DataTable
      rows={rows ?? []}
      rowKey={(r) => r.sn}
      loading={loading}
      emptyTitle="No schedule yet"
      emptyHint="Enter the amount and how it is repaid, then calculate."
      columns={[
        { key: 'sn', header: 'SN', render: (r) => <span className="num">{r.sn}</span> },
        { key: 'period', header: 'Period', render: (r) => r.period },
        { key: 'starting', header: 'Starting balance', align: 'right', render: (r) => <span className="num">{fmtMoney(r.starting)}</span> },
        { key: 'paid', header: 'Paid', align: 'right', render: (r) => <span className="num">{fmtMoney(r.paid)}</span> },
        { key: 'remaining', header: 'Remaining', align: 'right', render: (r) => <span className="num">{fmtMoney(r.remaining)}</span> },
        {
          key: 'state',
          header: 'State',
          render: (r) => {
            const s = scheduleState(r.state);
            return (
              <Group gap={6} wrap="nowrap">
                <StatusPill tone={s.tone}>{s.label}</StatusPill>
                {r.beforeEmpora ? (
                  <Text size="xs" c="dimmed">
                    in Rigo
                  </Text>
                ) : null}
              </Group>
            );
          },
        },
      ]}
    />
  );
}

/** Month-wise amounts: a BS month and an amount a row. */
export function MonthRows({ rows, onChange, target }) {
  const set = (i, patch) => onChange(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const last = rows[rows.length - 1];
  const next = last ? (last.month === 12 ? { year: last.year + 1, month: 1 } : { year: last.year, month: last.month + 1 }) : null;
  const total = monthWiseTotal(rows);
  return (
    <Stack gap="xs">
      {rows.map((r, i) => (
        <Group key={`${i}-${r.year}-${r.month}`} gap="xs" align="flex-end" wrap="nowrap">
          <BsMonthPicker value={{ year: r.year, month: r.month }} onChange={(v) => set(i, v)} label={i === 0 ? 'Month' : undefined} />
          <NumberInput
            label={i === 0 ? 'Amount (NPR)' : undefined}
            aria-label={i === 0 ? undefined : 'Amount (NPR)'}
            value={r.amount}
            onChange={(v) => set(i, { amount: v })}
            min={0}
            decimalScale={2}
            thousandSeparator=","
            w={160}
          />
          <ActionIcon variant="subtle" color="gray" aria-label="Remove month" onClick={() => onChange(rows.filter((_, j) => j !== i))}>
            <IconTrash size={16} stroke={1.6} />
          </ActionIcon>
        </Group>
      ))}
      <Group justify="space-between">
        <Button
          variant="subtle"
          size="xs"
          leftSection={<IconPlus size={14} stroke={1.6} />}
          onClick={() => onChange([...rows, { ...(next ?? { year: 2083, month: 1 }), amount: '' }])}
        >
          Add month
        </Button>
        <Text size="sm" c="dimmed">
          Total <span className="num">{fmtMoney(total)}</span>
          {target ? (
            <>
              {' '}
              of <span className="num">{fmtMoney(Number(target).toFixed(2))}</span>
            </>
          ) : null}
        </Text>
      </Group>
    </Stack>
  );
}
