import { Alert, Checkbox, Group, Modal, NumberInput, SegmentedControl, Select, Stack, Table, Tabs, Text, Button } from '@mantine/core';
import { IconInfoCircle } from '@tabler/icons-react';
import { safe } from '../../lib/bs';
import { formatBs } from '@/lib/bs-calendar';

/**
 * RigoHR's sandwich policy, per leave type: how weekly offs, public holidays and festival holidays between leave days,
 * just before a leave and just after it are treated. A cell is {leave, upTo}: leave = always charged as leave;
 * otherwise a day off, charged only once the leave is longer than upTo days (no upTo: never).
 */

export const KINDS = [
  { key: 'weeklyOff', label: 'Weekly off' },
  { key: 'publicHoliday', label: 'Public holiday' },
  { key: 'festivalHoliday', label: 'Festival holiday' },
];
export const POSITIONS = [
  { key: 'between', label: 'Between leave days' },
  { key: 'before', label: 'Before the leave' },
  { key: 'after', label: 'After the leave' },
];

const bs = (ad) => {
  const b = ad ? safe(ad) : null;
  return b ? formatBs(b) : '';
};

const cellOf = (policy, kind, pos) => policy?.[kind]?.[pos] ?? { leave: false, upTo: null };

/** What a cell means, in words. */
export function cellText(c) {
  if (c.leave) return 'Leave';
  if (c.upTo === null || c.upTo === undefined) return 'Day off';
  return `Day off up to ${c.upTo} day${c.upTo === 1 ? '' : 's'} of leave; longer: Leave`;
}

/**
 * The "Sandwich Policy" window of a leave request: Leave Clubbing (every day of the request and the days off next to
 * it, with how each is counted) and Leave Rule (the type's rules).
 */
export function SandwichPolicyModal({ opened, onClose, preview, typeName }) {
  const clubbing = preview?.clubbing ?? [];
  const rules = preview?.rules ?? [];
  return (
    <Modal opened={opened} onClose={onClose} title="Sandwich policy" size="lg">
      <Tabs defaultValue="clubbing" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="clubbing">Leave clubbing</Tabs.Tab>
          <Tabs.Tab value="rule">Leave rule</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="clubbing" pt="md">
          {clubbing.length ? (
            <Stack gap="sm">
              <Table withTableBorder striped={false} verticalSpacing={6} fz="sm">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Date</Table.Th>
                    <Table.Th>Day</Table.Th>
                    <Table.Th>Day type</Table.Th>
                    <Table.Th>Record</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {clubbing.map((r) => (
                    <Table.Tr key={r.date}>
                      <Table.Td>
                        <Text size="sm" className="num">
                          {bs(r.date)}
                        </Text>
                        <Text size="xs" c="dimmed" className="num">
                          {r.date}
                        </Text>
                      </Table.Td>
                      <Table.Td>{r.day}</Table.Td>
                      <Table.Td>{r.dayType}</Table.Td>
                      <Table.Td>
                        <Text size="sm" fw={r.record === 'Leave (sandwich)' ? 600 : 400} c={r.charged ? undefined : 'dimmed'}>
                          {r.record}
                        </Text>
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
              <Text size="sm">
                <Text span fw={600} className="num">
                  {preview.days}
                </Text>{' '}
                day{preview.days === 1 ? '' : 's'} of {typeName ?? 'leave'} counted.{' '}
                {preview.chargedOffDays?.length
                  ? `${preview.chargedOffDays.length} day${preview.chargedOffDays.length === 1 ? '' : 's'} off counted as leave.`
                  : 'No day off is counted as leave.'}
              </Text>
              {preview.bridge ? (
                <Text size="sm" c="dimmed">
                  {preview.bridge.explanation}.
                </Text>
              ) : null}
            </Stack>
          ) : (
            <Text size="sm" c="dimmed">
              Choose the dates and the leave type to see how each day is counted.
            </Text>
          )}
        </Tabs.Panel>
        <Tabs.Panel value="rule" pt="md">
          <Stack gap="md">
            <Alert variant="light" color="gray" icon={<IconInfoCircle size={16} stroke={1.6} />}>
              The rules are subject to clubbing rules, later requests and fair usage.
            </Alert>
            {rules.map((t) => (
              <Stack key={t.kind} gap={4}>
                <Group gap="xs">
                  <Text size="sm" fw={600}>
                    {t.title}
                  </Text>
                  {t.note ? (
                    <Text size="xs" c="dimmed">
                      {t.note}
                    </Text>
                  ) : null}
                </Group>
                <Table withTableBorder verticalSpacing={6} fz="sm">
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Description</Table.Th>
                      <Table.Th>Leave days</Table.Th>
                      <Table.Th>Treatment</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {t.rows.map((r) => (
                      <Table.Tr key={r.position}>
                        <Table.Td>{r.description}</Table.Td>
                        <Table.Td>{r.leaveDays}</Table.Td>
                        <Table.Td>{r.treatment}</Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </Stack>
            ))}
            {!rules.length ? (
              <Text size="sm" c="dimmed">
                Choose a leave type to see its rules.
              </Text>
            ) : null}
          </Stack>
        </Tabs.Panel>
      </Tabs>
    </Modal>
  );
}

/**
 * "Days off in and around leave" in the leave type drawer: a row per kind of day off and position, each "Day off" or
 * "Leave", with "unless longer than N days" for Day off. `value` is the type's own policy, or null while it follows
 * the old on/off sandwich rule (then `effective` is shown and the first change makes it the type's own).
 */
export function SandwichPolicyEditor({ value, effective, recommended, onChange, others = [], disabled }) {
  const policy = value ?? effective;
  const own = !!value;
  const setCell = (kind, pos, patch) => {
    const base = structuredClone(policy);
    base[kind] = { ...base[kind], [pos]: { ...cellOf(base, kind, pos), ...patch } };
    if (patch.leave) base[kind][pos].upTo = null;
    onChange(base);
  };
  const kinds = policy?.festivalRules ? KINDS : KINDS.filter((k) => k.key !== 'festivalHoliday');
  return (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">
        {own
          ? 'This type has its own rules.'
          : 'This type follows the sandwich rule switch: weekly offs and public holidays between leave days are counted when it is on. Change a row to give the type its own rules.'}
      </Text>
      {kinds.map((k) => (
        <Stack key={k.key} gap={6}>
          <Text size="sm" fw={600}>
            {k.label}
          </Text>
          {POSITIONS.map((p) => {
            const c = cellOf(policy, k.key, p.key);
            return (
              <Group key={p.key} gap="sm" wrap="wrap" align="center">
                <Text size="sm" w={140}>
                  {p.label}
                </Text>
                <SegmentedControl
                  size="xs"
                  disabled={disabled}
                  value={c.leave ? 'leave' : 'off'}
                  onChange={(v) => setCell(k.key, p.key, { leave: v === 'leave' })}
                  data={[
                    { value: 'off', label: 'Day off' },
                    { value: 'leave', label: 'Leave' },
                  ]}
                  aria-label={`${k.label}, ${p.label.toLowerCase()}`}
                />
                {!c.leave ? (
                  <Group gap={6} wrap="nowrap">
                    <Text size="xs" c="dimmed">
                      unless the leave is longer than
                    </Text>
                    <NumberInput
                      size="xs"
                      w={64}
                      min={0}
                      max={999}
                      allowDecimal={false}
                      placeholder="—"
                      disabled={disabled}
                      value={c.upTo ?? ''}
                      onChange={(v) => setCell(k.key, p.key, { upTo: v === '' || v === null ? null : Number(v) })}
                      aria-label={`${k.label}, ${p.label.toLowerCase()}: counted as leave once the leave is longer than`}
                    />
                    <Text size="xs" c="dimmed">
                      days
                    </Text>
                  </Group>
                ) : null}
              </Group>
            );
          })}
        </Stack>
      ))}
      <Checkbox
        label="Different rules for festival holidays"
        description="Otherwise festival holidays follow the public holiday rows"
        checked={!!policy?.festivalRules}
        disabled={disabled}
        onChange={(e) => onChange({ ...structuredClone(policy), festivalRules: e.currentTarget.checked })}
      />
      <Group gap="xs" wrap="wrap">
        {others.length ? (
          <Select
            size="xs"
            placeholder="Copy policy from another leave"
            data={others.map((o) => ({ value: o.id, label: o.name_en }))}
            value={null}
            disabled={disabled}
            onChange={(id) => {
              const o = others.find((x) => x.id === id);
              if (o) onChange(structuredClone(o.sandwich_policy ?? o.sandwich_effective));
            }}
            w={240}
            aria-label="Copy policy from another leave"
          />
        ) : null}
        {recommended ? (
          <Button size="xs" variant="default" disabled={disabled} onClick={() => onChange(structuredClone(recommended))}>
            Restore recommended
          </Button>
        ) : null}
        {own ? (
          <Button size="xs" variant="subtle" color="gray" disabled={disabled} onClick={() => onChange(null)}>
            Use the sandwich rule switch instead
          </Button>
        ) : null}
      </Group>
    </Stack>
  );
}
