import { Button, Group, NumberInput, SegmentedControl, SimpleGrid, Stack, Switch, Text } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { useEffect, useState } from 'react';
import { attendanceTools } from '../../api/attendanceTools';
import { ATT_MODES, cleanOtRule, emptyRule, OT_RULE_FIELDS, RULE_GRACE, RULE_SWITCHES } from '../../lib/attendanceRules';
import { toast } from '../../lib/toast';

/** The fields of one person's attendance rules (Rigo's Attendance Permission and Rules). */
export function AttendanceRuleForm({ value, onChange, disabled }) {
  const set = (k, v) => onChange({ ...value, [k]: v });
  return (
    <Stack gap="md">
      <Stack gap={4}>
        <Text size="sm" fw={500}>
          ATT mode
        </Text>
        <SegmentedControl
          data={ATT_MODES}
          value={value.attendanceMode}
          onChange={(v) => set('attendanceMode', v)}
          disabled={disabled}
          w="fit-content"
        />
      </Stack>
      <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm" verticalSpacing="sm">
        {RULE_SWITCHES.map((s) => (
          <Switch
            key={s.key}
            label={s.label}
            description={s.hint}
            checked={s.nullable ? value[s.key] !== false : !!value[s.key]}
            onChange={(e) => set(s.key, e.currentTarget.checked)}
            disabled={disabled}
          />
        ))}
      </SimpleGrid>
      <Stack gap={4}>
        <Text size="sm" fw={500}>
          Own grace
        </Text>
        <Text size="xs" c="dimmed">
          Minutes that replace the late penalty policy&apos;s grace for this person. Leave empty to follow the policy.
        </Text>
        <SimpleGrid cols={{ base: 2, sm: 4 }} spacing="sm">
          {RULE_GRACE.map((g) => (
            <NumberInput
              key={g.key}
              label={g.label}
              suffix=" min"
              min={0}
              max={g.max}
              allowDecimal={false}
              placeholder="Policy"
              value={value[g.key] ?? ''}
              onChange={(v) => set(g.key, v === '' || v === null ? null : Number(v))}
              disabled={disabled}
            />
          ))}
        </SimpleGrid>
      </Stack>
      <Stack gap={4}>
        <Text size="sm" fw={500}>
          Auto OT Rule
        </Text>
        <Text size="xs" c="dimmed">
          The person&apos;s own overtime rule. Leave empty to follow the company&apos;s attendance policy. The law still limits overtime to
          4 hours a day and 24 a week, paid at least 1.5 times.
        </Text>
        <SimpleGrid cols={{ base: 2, sm: 5 }} spacing="sm">
          {OT_RULE_FIELDS.map((f) => (
            <NumberInput
              key={f.key}
              label={f.label}
              suffix={f.suffix}
              prefix={f.prefix}
              min={f.min}
              max={f.max}
              step={f.decimal ? 0.25 : 1}
              decimalScale={f.decimal ? 2 : 0}
              allowDecimal={!!f.decimal}
              placeholder="Company"
              value={value.otPolicy?.[f.key] ?? ''}
              onChange={(v) => set('otPolicy', cleanOtRule({ ...value.otPolicy, [f.key]: v === '' || v === null ? null : Number(v) }))}
              disabled={disabled}
            />
          ))}
        </SimpleGrid>
      </Stack>
    </Stack>
  );
}

/** A window to change one person's rules; `onSaved(row)` gets the saved row. */
export function AttendanceRuleDrawer({ row, onClose, onSaved }) {
  const [draft, setDraft] = useState(emptyRule());
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (row) setDraft({ ...emptyRule(), ...row.rule });
  }, [row]);
  const save = async () => {
    setBusy(true);
    try {
      const r = await attendanceTools.saveRule(row.employeeId, draft);
      toast.ok(`Attendance rules saved for ${row.name}.`);
      onSaved?.(r.row);
      onClose();
    } catch (e) {
      toast.err(e, 'Not saved');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened={!!row} onClose={onClose} size="lg" title={row ? `Attendance rules: ${row.name} (${row.empCode})` : ''}>
      <Stack gap="lg">
        <AttendanceRuleForm value={draft} onChange={setDraft} disabled={busy} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} onClick={() => void save()}>
            Save rules
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}
