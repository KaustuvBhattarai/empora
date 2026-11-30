import { ActionIcon, Button, Checkbox, Group, Paper, SimpleGrid, Stack, Switch, Text, TextInput, Tooltip } from '@mantine/core';
import { IconClock, IconPlus, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { regularisation as regApi } from '../api';
import { useAuth } from '../auth/AuthProvider';
import { addDays, todayNpt } from '../lib/format';
import { checkLines, linesPayload, newLine, nextLine, recordedText } from '../lib/timeRequests';
import { toast } from '../lib/toast';
import { useQuery } from '../lib/useQuery';
import { ApprovalChainPreview } from './ApprovalChainPreview';
import { DateField } from './BsDatePicker';
import { EmployeePicker } from './EmployeePicker';
import { FormError, FormShell, UnsavedChangesGuard, useFormFeedback } from './form';

/** The form's checks for its lines, keyed `<line>.<field>` as the fields read them. */
export function lineProblems(lines, opts) {
  const { errors } = checkLines(lines, opts);
  const out = {};
  for (const [key, e] of Object.entries(errors)) for (const [f, msg] of Object.entries(e)) out[`${key}.${f}`] = msg;
  return out;
}

/**
 * The days of a time request (RigoHR's Time Request and Assign Time): per day the date, what the device recorded
 * (fetched for the employee), the check-in with its note and the check-out with its note and a Next day switch for a
 * check-out after midnight; "+ Next day" adds the following day.
 */
export function TimeLinesFields({ employeeId, lines, onChange, errors = {}, onClear }) {
  const today = todayNpt();
  const dates = lines
    .map((l) => l.localDate)
    .filter(Boolean)
    .sort();
  const from = dates[0];
  const to = dates.length ? [dates.at(-1), addDays(from, 30)].sort()[0] : undefined;
  const rec = useQuery(
    () => (employeeId && from ? regApi.recorded({ employeeId, from, to }) : Promise.resolve(null)),
    [employeeId, from, to],
  );
  const recorded = Object.fromEntries((rec.data?.days ?? []).map((d) => [d.localDate, d]));
  const set = (key, patch) => {
    onChange(lines.map((l) => (l.key === key ? { ...l, ...patch } : l)));
    for (const f of Object.keys(patch)) onClear?.(`${key}.${f}`);
  };
  const more = nextLine(lines, today);
  const err = (l, f) => errors[`${l.key}.${f}`];
  return (
    <Stack gap="sm">
      {lines.map((l, i) => {
        const day = recorded[l.localDate];
        return (
          <Paper key={l.key} withBorder p="sm" radius="md">
            <Stack gap="xs">
              <Group justify="space-between" align="flex-end" wrap="nowrap" gap="xs">
                <DateField
                  label={lines.length > 1 ? `Day ${i + 1}` : 'Date'}
                  value={l.localDate}
                  onChange={(v) => set(l.key, { localDate: v })}
                  maxDate={today}
                  required
                  error={err(l, 'localDate')}
                  w="100%"
                />
                {lines.length > 1 ? (
                  <Tooltip label="Remove this day">
                    <ActionIcon
                      variant="subtle"
                      color="gray"
                      size={36}
                      onClick={() => onChange(lines.filter((x) => x.key !== l.key))}
                      aria-label={`Remove day ${i + 1}`}
                    >
                      <IconTrash size={16} stroke={1.6} />
                    </ActionIcon>
                  </Tooltip>
                ) : null}
              </Group>
              <Text size="sm" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
                Device record:{' '}
                {!employeeId ? 'choose the employee' : rec.loading && !day ? 'loading…' : day ? recordedText(day) : 'nothing recorded'}
              </Text>
              <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="xs">
                <TextInput
                  label="Check-in"
                  placeholder="HH:MM"
                  leftSection={<IconClock size={16} stroke={1.6} />}
                  value={l.inTime}
                  onChange={(e) => set(l.key, { inTime: e.currentTarget.value })}
                  error={err(l, 'inTime')}
                />
                <TextInput
                  label="Check-in note"
                  value={l.inNote}
                  onChange={(e) => set(l.key, { inNote: e.currentTarget.value })}
                  error={err(l, 'inNote')}
                  maxLength={500}
                />
                <div>
                  <TextInput
                    label="Check-out"
                    placeholder="HH:MM"
                    leftSection={<IconClock size={16} stroke={1.6} />}
                    value={l.outTime}
                    onChange={(e) => set(l.key, { outTime: e.currentTarget.value })}
                    error={err(l, 'outTime')}
                  />
                  <Switch
                    mt={6}
                    size="xs"
                    label="Next day"
                    checked={l.outNextDay}
                    onChange={(e) => set(l.key, { outNextDay: e.currentTarget.checked })}
                  />
                </div>
                <TextInput
                  label="Check-out note"
                  value={l.outNote}
                  onChange={(e) => set(l.key, { outNote: e.currentTarget.value })}
                  error={err(l, 'outNote')}
                  maxLength={500}
                />
              </SimpleGrid>
            </Stack>
          </Paper>
        );
      })}
      {lines.length < 31 ? (
        <Group>
          <Button
            variant="subtle"
            leftSection={<IconPlus size={16} stroke={1.7} />}
            disabled={!more}
            aria-label="Add the next day"
            onClick={() => more && onChange([...lines, more])}
          >
            Next day
          </Button>
        </Group>
      ) : null}
    </Stack>
  );
}

/**
 * Assign Time (RigoHR's, from Time Requests and the Assign time page): the employee, then their days. HR's assignment
 * is approved at once, without the approval chain, and listed with "Admin"; "Send for approval instead" files it for
 * the employee through their chain. A manager always sends it for approval.
 */
export function AssignTimeForm({ onDone, onCancel, initialDate, initialEmployeeId = null, initialLine = null }) {
  const { hasRole } = useAuth();
  const isHr = hasRole('hr');
  const [employeeId, setEmployeeId] = useState(initialEmployeeId);
  // Opened from a day (an employee's Attendance tab): that day, with what the device recorded already in the times.
  const [lines, setLines] = useState(() => [{ ...newLine(initialDate ?? todayNpt()), ...(initialLine ?? {}) }]);
  const [viaChain, setViaChain] = useState(!isHr);
  const fb = useFormFeedback();
  const assign = isHr && !viaChain;
  const dirty = lines.some((l) => l.inTime || l.outTime || l.inNote || l.outNote);
  const validate = () => ({ employeeId: employeeId ? null : 'Choose the employee', ...lineProblems(lines) });
  const submit = async () => {
    const body = { employeeId, lines: linesPayload(lines) };
    if (assign) {
      const r = await regApi.assign(body);
      // Past the day's limits for hand-entered attendance it waits for a second HR user (SEC-C-03).
      if (r.pending) toast.info(r.message, 'Waiting for a second approval');
      else toast.ok('Time assigned. The punches are saved and the days recalculated.');
    } else {
      await regApi.create(body);
      toast.ok('Time request sent for approval.');
    }
    setLines([newLine(lines[0]?.localDate ?? todayNpt())]);
    onDone?.();
  };
  return (
    <FormShell feedback={fb} validate={validate} onSubmit={submit} aria-label="Assign time">
      <UnsavedChangesGuard when={dirty && !fb.submitting} message="This time has not been saved." />
      <EmployeePicker
        value={employeeId}
        onChange={(v) => {
          setEmployeeId(v);
          fb.clear('employeeId');
        }}
        label="Employee"
        required
        error={fb.errors.employeeId}
      />
      <TimeLinesFields employeeId={employeeId} lines={lines} onChange={setLines} errors={fb.errors} onClear={fb.clear} />
      {isHr ? (
        <Checkbox
          label="Send for approval instead"
          description="The request goes through the employee's approval chain, as if they had asked."
          checked={viaChain}
          onChange={(e) => setViaChain(e.currentTarget.checked)}
        />
      ) : null}
      {assign ? (
        <Text size="sm" c="dimmed">
          Assignments are approved at once, without the approval chain, and recorded in the audit log.
        </Text>
      ) : employeeId ? (
        <ApprovalChainPreview objectType="regularisation_request" employeeId={employeeId} />
      ) : null}
      <FormError feedback={fb} title="Time not saved" />
      <Group justify="flex-end">
        {onCancel ? (
          <Button variant="default" onClick={onCancel}>
            Cancel
          </Button>
        ) : null}
        <Button type="submit" loading={fb.submitting}>
          {assign ? 'Assign time' : 'Send for approval'}
        </Button>
      </Group>
    </FormShell>
  );
}
