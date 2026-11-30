import { Alert, Button, Group, Input, Paper, SegmentedControl, SimpleGrid, Stack, Textarea, TextInput } from '@mantine/core';
import { IconClock, IconInfoCircle } from '@tabler/icons-react';
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { punch as punchApi, regularisation as regApi } from '../../api';
import { useAuth } from '../../auth/AuthProvider';
import { DateField } from '../../components/BsDatePicker';
import { EmployeePicker } from '../../components/EmployeePicker';
import { FormError, FormShell, UnsavedChangesGuard, useFormFeedback } from '../../components/form';
import { PageHeader } from '../../components/PageHeader';
import { statusLabel } from '../../components/StatusBadge';
import { nptInstant, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';

const TIME_RE = /^([01]\d|2[0-3]):[0-5]\d$/;

/** Fix a punch on behalf of a worker. HR entries are applied immediately (audited); managers raise a request. */
export default function FixPunchPage() {
  const { hasRole } = useAuth();
  // "Fix time" on a day (Who's in) opens this page with the person and the date filled in.
  const [params] = useSearchParams();
  const [employeeId, setEmployeeId] = useState(params.get('employeeId') || null);
  const [date, setDate] = useState(/^\d{4}-\d{2}-\d{2}$/.test(params.get('date') ?? '') ? params.get('date') : todayNpt());
  const [time, setTime] = useState('18:00');
  const [direction, setDirection] = useState('out');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const isHr = hasRole('hr');
  const timeOk = TIME_RE.test(time);
  const fb = useFormFeedback();
  const field = (setter, name) => (v) => {
    setter(v);
    fb.clear(name);
  };
  // The form's own checks (UX-005), keyed like the server's fields.
  const validate = () => ({
    employeeId: employeeId ? null : 'Choose the employee',
    localDate: date ? null : 'Choose the date',
    time: timeOk ? null : 'Use HH:MM, for example 18:05',
    reason: reason.trim().length >= 3 ? null : 'Give a reason of at least 3 characters',
  });
  const submit = async () => {
    setBusy(true);
    try {
      if (isHr) {
        const r = await punchApi.manual({ employeeId, localDate: date, time, direction, reason });
        // Past the daily limit for hand-entered attendance the punch waits for a second HR user (SEC-C-03).
        if (r.pending) toast.info(r.message, 'Waiting for a second approval');
        else
          toast.ok(
            r.duplicate
              ? 'That punch already existed.'
              : `Punch saved. The day is now ${r.day?.status ? statusLabel(r.day.status).toLowerCase() : 'recalculated'}.`,
          );
      } else {
        await regApi.create({
          employeeId,
          localDate: date,
          kind: 'missed_punch',
          punchTime: nptInstant(date, time),
          punchDirection: direction,
          reason,
        });
        toast.ok('Correction request sent for approval.');
      }
      setReason('');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap={0} maw={560}>
      <PageHeader
        title="Fix a punch"
        subtitle={
          isHr
            ? 'Add a missed clock-in or clock-out. HR entries apply immediately and are written to the audit log.'
            : 'Add a missed clock-in or clock-out. It is sent as an attendance correction and approved through the normal chain.'
        }
      />
      <Paper withBorder p="lg">
        <FormShell feedback={fb} validate={validate} onSubmit={submit} aria-label="Fix a punch">
          <UnsavedChangesGuard when={!!reason.trim() && !fb.submitting} message="This punch has not been saved." />
          <EmployeePicker value={employeeId} onChange={field(setEmployeeId, 'employeeId')} required error={fb.errors.employeeId} />
          <DateField
            label="Date"
            value={date}
            onChange={field(setDate, 'localDate')}
            maxDate={todayNpt()}
            required
            error={fb.errors.localDate}
          />
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <TextInput
              label="Time"
              description="24-hour clock, Nepal time"
              value={time}
              onChange={(e) => field(setTime, 'time')(e.currentTarget.value)}
              placeholder="HH:MM"
              required
              leftSection={<IconClock size={16} stroke={1.6} />}
              error={(time && !timeOk ? 'Use HH:MM, for example 18:05' : undefined) ?? fb.errors.time ?? fb.errors.punchTime}
            />
            <Input.Wrapper label="Punch type" description="Which punch was missed">
              <SegmentedControl
                fullWidth
                mt={4}
                value={direction}
                onChange={(v) => setDirection(v)}
                data={[
                  { value: 'in', label: 'Clock-in' },
                  { value: 'out', label: 'Clock-out' },
                ]}
              />
            </Input.Wrapper>
          </SimpleGrid>
          <Textarea
            label="Reason"
            description="The employee sees this next to the entry."
            required
            value={reason}
            onChange={(e) => field(setReason, 'reason')(e.currentTarget.value)}
            error={fb.errors.reason}
            autosize
            minRows={2}
            placeholder="For example: forgot to clock out after the evening shift"
          />
          <Alert variant="light" color="gray" icon={<IconInfoCircle size={18} stroke={1.6} />}>
            The employee can see this entry and your reason in their own punch log.
          </Alert>
          <FormError feedback={fb} title="Punch not saved" />
          <Group justify="flex-end">
            <Button type="submit" loading={busy}>
              {isHr ? 'Save punch' : 'Send for approval'}
            </Button>
          </Group>
        </FormShell>
      </Paper>
    </Stack>
  );
}
