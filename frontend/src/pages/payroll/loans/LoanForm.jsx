import { Alert, Button, Group, Modal, NumberInput, SegmentedControl, Select, SimpleGrid, Stack, Text, TextInput } from '@mantine/core';
import { useMemo, useState } from 'react';
import { ledger } from '../../../api/ledger';
import { BsMonthPicker, DateField } from '../../../components/BsDatePicker';
import { EmployeePicker } from '../../../components/EmployeePicker';
import { fmtMoney, safeAdToBs, todayNpt } from '../../../lib/format';
import { KIND_LABEL, loanBody } from '../../../lib/loans';
import { toast } from '../../../lib/toast';
import { MonthRows, ScheduleTable } from './ScheduleTable';

function blank(employeeId) {
  const bs = safeAdToBs(todayNpt());
  const start = { year: bs?.year ?? 2083, month: bs?.month ?? 1 };
  return {
    schemeId: null,
    employeeId: employeeId ?? null,
    amount: '',
    takenOn: null,
    installments: '',
    emi: '',
    accountRef: '',
    mode: 'fixed',
    months: [{ ...start, amount: '' }],
    startYear: start.year,
    startMonth: start.month,
    note: '',
  };
}

/**
 * Rigo's Add Loan or Advance: the head first, then the fields its kind asks for. An Advance is repaid over a number of
 * instalments; a Loan Repayment has the number of repayments, the monthly repayment amount and the loan account; a
 * General Advance is a fixed monthly amount or month-wise amounts. Calculate shows the schedule before saving.
 */
export function LoanForm({ opened, onClose, onSaved, schemes, employeeId }) {
  const [form, setForm] = useState(() => blank(employeeId));
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const active = useMemo(() => (schemes ?? []).filter((s) => s.active), [schemes]);
  const scheme = active.find((s) => s.id === form.schemeId) ?? null;
  const set = (patch) => {
    setForm((f) => ({ ...f, ...patch }));
    setPreview(null);
  };
  const built = loanBody(form, scheme);
  const close = () => {
    setForm(blank(employeeId));
    setPreview(null);
    onClose();
  };
  const calculate = async () => {
    if (built.error) return toast.err(built.error);
    setBusy(true);
    try {
      const { employeeId: _e, ...body } = built;
      setPreview(await ledger.previewLoan(body));
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const save = async () => {
    if (!form.employeeId) return toast.err('Choose the employee.');
    if (built.error) return toast.err(built.error);
    setBusy(true);
    try {
      const r = await ledger.createLoan(built);
      toast.ok(`${scheme.name} saved: ${r.installments} instalments of up to ${fmtMoney(r.emi)}.`);
      close();
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const start = (
    <BsMonthPicker
      label="Payment starts from"
      value={{ year: form.startYear, month: form.startMonth }}
      onChange={(v) => set({ startYear: v.year, startMonth: v.month })}
    />
  );
  return (
    <Modal opened={opened} onClose={close} title="Add loan or advance" size="xl" centered>
      <Stack>
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <Select
            label="Loan or advance"
            placeholder="Choose the head"
            required
            data={active.map((s) => ({ value: s.id, label: `${s.name} (${KIND_LABEL[s.kind] ?? s.kind})` }))}
            value={form.schemeId}
            onChange={(v) => set({ schemeId: v, mode: 'fixed' })}
          />
          <EmployeePicker value={form.employeeId} onChange={(v) => set({ employeeId: v })} required />
          <NumberInput
            label={scheme?.kind === 'loan' ? 'Loan amount (NPR)' : 'Advance amount (NPR)'}
            required
            value={form.amount}
            onChange={(v) => set({ amount: v })}
            min={0}
            decimalScale={2}
            thousandSeparator=","
          />
          <DateField label="Taken on" value={form.takenOn} onChange={(v) => set({ takenOn: v })} />
        </SimpleGrid>
        {scheme?.kind === 'general_advance' ? (
          <SegmentedControl
            value={form.mode}
            onChange={(v) => set({ mode: v })}
            data={[
              { value: 'fixed', label: 'Fixed monthly amount' },
              { value: 'month_wise', label: 'Month-wise amount' },
            ]}
          />
        ) : null}
        {!scheme ? null : scheme.kind === 'general_advance' && form.mode === 'month_wise' ? (
          <MonthRows rows={form.months} onChange={(months) => set({ months })} target={form.amount} />
        ) : scheme.kind === 'loan' ? (
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <NumberInput
              label="Number of repayments"
              required
              value={form.installments}
              onChange={(v) => set({ installments: v })}
              min={1}
            />
            <NumberInput
              label="Monthly repayment amount (NPR)"
              required
              value={form.emi}
              onChange={(v) => set({ emi: v })}
              min={0}
              decimalScale={2}
              thousandSeparator=","
            />
            <TextInput label="Loan account" value={form.accountRef} onChange={(e) => set({ accountRef: e.currentTarget.value })} />
            {start}
          </SimpleGrid>
        ) : (
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <NumberInput
              label="Number of instalments"
              required
              value={form.installments}
              onChange={(v) => set({ installments: v })}
              min={1}
            />
            {start}
          </SimpleGrid>
        )}
        <TextInput label="Note" value={form.note} onChange={(e) => set({ note: e.currentTarget.value })} placeholder="Optional" />
        {preview ? (
          <Stack gap="xs">
            <Text size="sm">
              {preview.installments} instalments of up to <span className="num">{fmtMoney(preview.emi)}</span>, ending{' '}
              {preview.schedule[preview.schedule.length - 1]?.period}.
            </Text>
            <ScheduleTable rows={preview.schedule} />
          </Stack>
        ) : scheme && built.error ? (
          <Alert variant="light" color="gray">
            {built.error}
          </Alert>
        ) : null}
        <Text size="xs" c="dimmed">
          Each head is recovered on its own payslip line, from the month repayment starts.
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={close}>
            Cancel
          </Button>
          <Button variant="default" loading={busy} disabled={!!built.error} onClick={calculate}>
            Calculate
          </Button>
          <Button loading={busy} disabled={!!built.error || !form.employeeId} onClick={save}>
            Save
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
