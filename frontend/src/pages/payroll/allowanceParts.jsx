import { Alert, Button, Group, NumberInput, Select, Stack, Text, Textarea } from '@mantine/core';
import { useState } from 'react';
import { workforce } from '../../api/workforce';
import { DateField } from '../../components/BsDatePicker';
import { EmployeePicker } from '../../components/EmployeePicker';
import { Drawer } from '../../components/Panel';
import { daysIn, paysText, requestValid } from '../../lib/allowanceTypes';
import { addDays, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const EMPTY = { employeeId: null, allowanceTypeId: null, fromDate: '', toDate: '', units: '', reason: '' };

/**
 * Rigo's Allowance Request form: a type, the dates, the units and a reason. With `assign`, a manager or HR asks for
 * an employee (Rigo's Assign request); the request then follows that employee's approval chain. `pastDays` is the
 * company's "Allowance and overtime can be requested for the last N days" for allowances (none: no limit).
 */
export function AllowanceRequestDrawer({ opened, onClose, onSaved, assign = false, pastDays = null }) {
  const today = todayNpt();
  const oldest = pastDays == null ? null : addDays(today, -pastDays);
  const [f, setF] = useState({ ...EMPTY, fromDate: today, toDate: today });
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const who = assign ? f.employeeId : null;
  const typesQ = useQuery(() => workforce.allowanceTypes(who ? { employeeId: who } : {}), [who], { enabled: opened && (!assign || !!who) });
  const types = typesQ.data?.types ?? [];
  const type = types.find((t) => t.id === f.allowanceTypeId) ?? null;
  const close = () => {
    setF({ ...EMPTY, fromDate: today, toDate: today });
    onClose();
  };
  const save = async () => {
    setBusy(true);
    try {
      const body = {
        allowanceTypeId: f.allowanceTypeId,
        fromDate: f.fromDate,
        toDate: f.toDate,
        units: Number(f.units),
        reason: f.reason.trim(),
      };
      if (assign) await workforce.assignAllowance({ ...body, employeeId: f.employeeId });
      else await workforce.requestAllowance(body);
      toast.ok('Request sent for approval.');
      setF({ ...EMPTY, fromDate: today, toDate: today });
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const days = daysIn(f.fromDate, f.toDate);
  return (
    <Drawer
      opened={opened}
      onClose={close}
      position="right"
      size="md"
      title={assign ? 'Assign an allowance request' : 'Request an allowance'}
    >
      <Stack gap="md">
        {assign ? <EmployeePicker required value={f.employeeId} onChange={set('employeeId')} /> : null}
        {!typesQ.loading && opened && (!assign || who) && types.length === 0 ? (
          <Alert color="gray" variant="light">
            No allowance type is open to {assign ? 'this employee' : 'you'}. Payroll adds the types in Payroll setup.
          </Alert>
        ) : null}
        <Select
          label="Allowance"
          required
          data={types.map((t) => ({ value: t.id, label: t.name }))}
          value={f.allowanceTypeId}
          onChange={set('allowanceTypeId')}
          disabled={!types.length}
          description={type ? paysText(type) : undefined}
        />
        <Group grow>
          <DateField
            label="From"
            required
            value={f.fromDate}
            onChange={set('fromDate')}
            {...(oldest ? { minDate: oldest, description: `Up to ${pastDays} days back.` } : {})}
          />
          <DateField label="To" required value={f.toDate} onChange={set('toDate')} {...(f.fromDate ? { minDate: f.fromDate } : {})} />
        </Group>
        <NumberInput
          label={type?.unit === 'count' ? 'Units' : 'Days'}
          required
          min={0.5}
          step={0.5}
          decimalScale={2}
          value={f.units}
          onChange={set('units')}
          description={
            type
              ? [
                  type.unit === 'day' && days > 0 ? `At most ${days} for these dates.` : null,
                  type.maxUnits ? `At most ${type.maxUnits} in one request.` : null,
                ]
                  .filter(Boolean)
                  .join(' ') || undefined
              : undefined
          }
        />
        <Textarea
          label="Reason"
          required
          autosize
          minRows={2}
          maxLength={1000}
          value={f.reason}
          onChange={(e) => set('reason')(e.currentTarget.value)}
        />
        <Text size="xs" c="dimmed">
          Once approved, it is paid on your next payslip.
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={close}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!requestValid(f, type) || (assign && !f.employeeId)} onClick={save}>
            Send for approval
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}
