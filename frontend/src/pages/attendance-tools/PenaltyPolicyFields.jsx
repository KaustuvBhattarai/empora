import { ActionIcon, Button, Group, NumberInput, SegmentedControl, SimpleGrid, Stack, Switch, Text } from '@mantine/core';
import { IconPlus, IconX } from '@tabler/icons-react';
import { slabRanges, sortSlabs } from '../../lib/attendanceRules';

const num = (v, fallback) => (v === '' || v === null || v === undefined || Number.isNaN(Number(v)) ? fallback : Number(v));

function Minutes({ label, value, onChange, disabled, max = 240, description }) {
  return (
    <NumberInput
      label={label}
      description={description}
      suffix=" min"
      min={0}
      max={max}
      allowDecimal={false}
      value={value}
      onChange={(v) => onChange(num(v, 0))}
      disabled={disabled}
    />
  );
}

function Days({ label, value, onChange, disabled, description }) {
  return (
    <NumberInput
      label={label}
      description={description}
      suffix=" day(s)"
      min={0}
      max={31}
      step={0.25}
      decimalScale={2}
      value={value}
      onChange={(v) => onChange(num(v, 0))}
      disabled={disabled}
    />
  );
}

/** Slabs: `key` is the threshold (count of irregular days, or minutes above), each with its days. */
function Slabs({ slabs, keyName, label, unit, onChange, disabled }) {
  const rows = slabs ?? [];
  const set = (i, patch) => onChange(rows.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  const next = rows.length ? Math.max(...rows.map((s) => s[keyName])) + 1 : keyName === 'count' ? 4 : 45;
  return (
    <Stack gap={6}>
      <Text size="sm" fw={500}>
        {label}
      </Text>
      {rows.map((s, i) => (
        <Group key={i} gap="xs" align="flex-end" wrap="nowrap">
          <NumberInput
            aria-label={keyName === 'count' ? 'Irregular days' : 'Minutes above'}
            prefix={keyName === 'count' ? '' : 'Above '}
            suffix={unit}
            min={keyName === 'count' ? 1 : 0}
            max={keyName === 'count' ? 31 : 10000}
            allowDecimal={false}
            value={s[keyName]}
            onChange={(v) => set(i, { [keyName]: num(v, 1) })}
            onBlur={() => onChange(sortSlabs(rows, keyName))}
            disabled={disabled}
            w={150}
          />
          <NumberInput
            aria-label="Penalty days"
            suffix=" day(s)"
            min={0}
            max={31}
            step={0.25}
            decimalScale={2}
            value={s.days}
            onChange={(v) => set(i, { days: num(v, 0) })}
            disabled={disabled}
            w={130}
          />
          <ActionIcon
            variant="subtle"
            color="gray"
            aria-label="Remove this slab"
            onClick={() => onChange(rows.filter((_, j) => j !== i))}
            disabled={disabled}
            mb={4}
          >
            <IconX size={14} />
          </ActionIcon>
        </Group>
      ))}
      <Group>
        <Button
          size="compact-sm"
          variant="subtle"
          leftSection={<IconPlus size={14} />}
          disabled={disabled || rows.length >= 20}
          onClick={() => onChange([...rows, { [keyName]: next, days: 0.5 }])}
        >
          Add slab
        </Button>
      </Group>
    </Stack>
  );
}

/** Rigo's Direct Cut-Off Penalty Policy (HKU's policy in effect). */
export function CutoffFields({ value, onChange, disabled }) {
  const set = (k, v) => onChange({ ...value, [k]: v });
  const setIn = (k, v) => onChange({ ...value, checkIn: { ...value.checkIn, [k]: v } });
  const setOut = (k, v) => onChange({ ...value, checkOut: { ...value.checkOut, [k]: v } });
  const out = value.checkOut;
  return (
    <Stack gap="md">
      <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="md">
        <Stack gap="sm">
          <Text size="sm" fw={600}>
            Check-in
          </Text>
          <Minutes label="Grace" value={value.checkIn.graceMin} onChange={(v) => setIn('graceMin', v)} disabled={disabled} />
          <Switch
            label="Deduct after the forced penalty start"
            checked={value.checkIn.cutoffEnabled}
            onChange={(e) => setIn('cutoffEnabled', e.currentTarget.checked)}
            disabled={disabled}
          />
          <Minutes
            label="Forced penalty start"
            description="Minutes after the check-in time"
            max={720}
            value={value.checkIn.cutoffMin}
            onChange={(v) => setIn('cutoffMin', Math.max(1, v))}
            disabled={disabled || !value.checkIn.cutoffEnabled}
          />
        </Stack>
        <Stack gap="sm">
          <Switch
            label="Check-out penalties"
            checked={out.enabled}
            onChange={(e) => setOut('enabled', e.currentTarget.checked)}
            disabled={disabled}
          />
          <Minutes label="Grace" value={out.graceMin} onChange={(v) => setOut('graceMin', v)} disabled={disabled || !out.enabled} />
          <Switch
            label="Count early check-outs as irregular days"
            checked={out.regular}
            onChange={(e) => setOut('regular', e.currentTarget.checked)}
            disabled={disabled || !out.enabled}
          />
          <Switch
            label="Deduct before the forced penalty start"
            checked={out.cutoffEnabled}
            onChange={(e) => setOut('cutoffEnabled', e.currentTarget.checked)}
            disabled={disabled || !out.enabled}
          />
          <Minutes
            label="Forced penalty start"
            description="Minutes before the check-out time"
            max={720}
            value={out.cutoffMin}
            onChange={(v) => setOut('cutoffMin', Math.max(1, v))}
            disabled={disabled || !out.enabled || !out.cutoffEnabled}
          />
        </Stack>
      </SimpleGrid>
      <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="md">
        <Days label="Forced cut-off deducts" value={value.cutoffDays} onChange={(v) => set('cutoffDays', v)} disabled={disabled} />
        <Days
          label="Missing check-out deducts"
          description="Incomplete attendance"
          value={value.incompleteDays}
          onChange={(v) => set('incompleteDays', v)}
          disabled={disabled}
        />
      </SimpleGrid>
      <Stack gap={4}>
        <Text size="sm" fw={500}>
          When two penalties fall on one day
        </Text>
        <SegmentedControl
          w="fit-content"
          data={[
            { value: 'highest', label: 'Take the highest' },
            { value: 'both', label: 'Add both' },
          ]}
          value={value.sameDay}
          onChange={(v) => set('sameDay', v)}
          disabled={disabled}
        />
      </Stack>
      <Slabs
        slabs={value.slabs}
        keyName="count"
        unit=" days"
        label="Repeated irregularity: irregular days in a month deduct"
        onChange={(v) => set('slabs', v)}
        disabled={disabled}
      />
      {value.slabs?.length ? (
        <Text size="xs" c="dimmed">
          {slabRanges(value.slabs).join('; ')}. The highest slab reached applies.
        </Text>
      ) : null}
    </Stack>
  );
}

function ProgressiveSide({ title, value, onChange, disabled, toggle }) {
  const set = (k, v) => onChange({ ...value, [k]: v });
  const off = disabled || !value.enabled;
  return (
    <Stack gap="sm">
      {toggle ? (
        <Switch label={title} checked={value.enabled} onChange={(e) => set('enabled', e.currentTarget.checked)} disabled={disabled} />
      ) : (
        <Text size="sm" fw={600}>
          {title}
        </Text>
      )}
      <Group grow>
        <Minutes label="Daily grace" value={value.dailyGraceMin} onChange={(v) => set('dailyGraceMin', v)} disabled={off} />
        <Minutes
          label="Monthly grace"
          max={3000}
          value={value.monthlyGraceMin}
          onChange={(v) => set('monthlyGraceMin', v)}
          disabled={off}
        />
      </Group>
      <Switch
        label="Exclude month grace time from penalty"
        description="Past the monthly grace, every minute counts"
        checked={value.excludeMonthlyGrace}
        onChange={(e) => set('excludeMonthlyGrace', e.currentTarget.checked)}
        disabled={off}
      />
      <Slabs
        slabs={value.slabs}
        keyName="overMin"
        unit=" min"
        label="Minutes in the month after the grace deduct"
        onChange={(v) => set('slabs', v)}
        disabled={off}
      />
    </Stack>
  );
}

/** Rigo's Progressive Penalty Policy. */
export function ProgressiveFields({ value, onChange, disabled }) {
  return (
    <Stack gap="md">
      <Stack gap={4}>
        <Text size="sm" fw={500}>
          Count late minutes from
        </Text>
        <SegmentedControl
          w="fit-content"
          data={[
            { value: 'afterGrace', label: 'After the daily grace' },
            { value: 'shiftStart', label: 'The shift start' },
          ]}
          value={value.countFrom}
          onChange={(v) => onChange({ ...value, countFrom: v })}
          disabled={disabled}
        />
      </Stack>
      <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="lg">
        <ProgressiveSide
          title="Check-in"
          value={value.checkIn}
          onChange={(v) => onChange({ ...value, checkIn: v })}
          disabled={disabled}
          toggle
        />
        <ProgressiveSide
          title="Check-out penalties"
          value={value.checkOut}
          onChange={(v) => onChange({ ...value, checkOut: v })}
          disabled={disabled}
          toggle
        />
      </SimpleGrid>
    </Stack>
  );
}
