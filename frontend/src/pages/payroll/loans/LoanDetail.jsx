import { Alert, Button, Group, Modal, NumberInput, SimpleGrid, Stack, Text, TextInput } from '@mantine/core';
import { useEffect, useState } from 'react';
import { ledger } from '../../../api/ledger';
import { Field } from '../../../components/Kpi';
import { fmtAd, fmtMoney } from '../../../lib/format';
import { deductedOf, monthWiseTotal } from '../../../lib/loans';
import { toast } from '../../../lib/toast';
import { useQuery } from '../../../lib/useQuery';
import { MonthRows, ScheduleTable } from './ScheduleTable';

/** Rigo's View of a loan or advance: the summary, then the payment schedule with each month Paid, Skip or Pending. */
export function LoanDetail({ loanId, onClose }) {
  const q = useQuery(() => (loanId ? ledger.loanSchedule(loanId) : Promise.resolve(null)), [loanId]);
  const d = q.data;
  const l = d?.loan;
  return (
    <Modal opened={!!loanId} onClose={onClose} title={l ? `${l.scheme_name ?? 'Loan instalment'}: ${l.name}` : 'Loan'} size="xl" centered>
      <Stack>
        {l ? (
          <SimpleGrid cols={{ base: 2, sm: 4 }}>
            <Field label="Amount">{fmtMoney(l.principal)}</Field>
            <Field label="Deducted">{fmtMoney(deductedOf(l))}</Field>
            <Field label="Remaining">{fmtMoney(l.remaining)}</Field>
            <Field label={l.schedule_mode === 'month_wise' ? 'Repaid' : 'Monthly deduction'}>
              {l.schedule_mode === 'month_wise' ? 'Month-wise amounts' : fmtMoney(l.emi)}
            </Field>
            <Field label="Taken on">{l.taken_on ? fmtAd(l.taken_on) : '—'}</Field>
            <Field label="To be paid over">{l.installments} months</Field>
            <Field label="Payment starts from">{l.start_label}</Field>
            <Field label="Ends">{d.endLabel ?? '—'}</Field>
            {l.account_ref ? <Field label="Loan account">{l.account_ref}</Field> : null}
            {Number(l.opening_repaid) > 0 ? <Field label="Deducted in Rigo">{fmtMoney(l.opening_repaid)}</Field> : null}
          </SimpleGrid>
        ) : null}
        {d?.paused ? (
          <Alert variant="light" color="yellow">
            Recovery is paused: each month payroll runs without an instalment is a Skip, and the end moves a month later.
          </Alert>
        ) : null}
        {d && Number(d.unplanned) > 0 ? (
          <Alert variant="light" color="yellow">
            {fmtMoney(d.unplanned)} is not in any month of the plan (a month was skipped). Change the months to recover it.
          </Alert>
        ) : null}
        <ScheduleTable rows={d?.schedule} loading={q.loading} />
      </Stack>
    </Modal>
  );
}

/**
 * Change a loan or advance: the monthly amount (or the months still to come of a month-wise plan), pause or resume
 * recovery, or close it (with a reason when money is still owed).
 */
export function LoanChange({ change, onClose, onSaved }) {
  const [state, setState] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!change) return setState(null);
    const { loan } = change;
    setState({ emi: Number(loan.emi), note: loan.note ?? '', reason: '', months: [] });
    if (change.action === 'emi' && loan.schedule_mode === 'month_wise') {
      ledger
        .loanSchedule(loan.id)
        .then((d) =>
          setState((s) => ({
            ...s,
            months: d.schedule
              .filter((r) => r.state === 'pending')
              .map((r) => ({ year: r.bsYear, month: r.bsMonth, amount: Number(r.paid) })),
          })),
        )
        .catch((e) => toast.err(e));
    }
  }, [change]);
  if (!change || !state) return null;
  const { loan, action } = change;
  const owed = Number(loan.remaining);
  const monthWise = loan.schedule_mode === 'month_wise';
  const title =
    action === 'emi'
      ? monthWise
        ? 'Change the months'
        : 'Change the monthly deduction'
      : action === 'paused'
        ? 'Pause recovery'
        : action === 'active'
          ? 'Resume recovery'
          : 'Close';
  const body = () => {
    if (action !== 'emi') return { status: action, ...(state.reason.trim() ? { reason: state.reason.trim() } : {}) };
    if (monthWise) {
      return {
        schedule: state.months
          .filter((r) => Number(r.amount) > 0)
          .map((r) => ({ bsYear: r.year, bsMonth: r.month, amount: Number(r.amount).toFixed(2) })),
      };
    }
    return { emi: Number(state.emi).toFixed(2), ...(state.note !== (loan.note ?? '') ? { note: state.note } : {}) };
  };
  const save = async () => {
    setBusy(true);
    try {
      await ledger.updateLoan(loan.id, body());
      toast.ok(
        action === 'emi'
          ? 'Saved.'
          : action === 'paused'
            ? 'Recovery paused: no instalment is taken until it is resumed.'
            : action === 'active'
              ? 'Recovery resumed.'
              : 'Closed.',
      );
      onClose();
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const invalid =
    (action === 'emi' && !monthWise && !(Number(state.emi) > 0)) ||
    (action === 'emi' && monthWise && monthWiseTotal(state.months) !== owed.toFixed(2)) ||
    (action === 'closed' && owed > 0 && !state.reason.trim());
  return (
    <Modal opened onClose={onClose} title={title} size={monthWise && action === 'emi' ? 'lg' : 'md'} centered>
      <Stack>
        <Text size="sm" c="dimmed">
          {loan.emp_code} {loan.name}: {fmtMoney(loan.principal)}, {fmtMoney(deductedOf(loan))} deducted, {fmtMoney(loan.remaining)}{' '}
          remaining. Instalments already taken are never changed.
        </Text>
        {action === 'emi' && monthWise ? (
          <MonthRows rows={state.months} onChange={(months) => setState({ ...state, months })} target={owed} />
        ) : action === 'emi' ? (
          <>
            <NumberInput
              label="Monthly deduction (NPR)"
              value={state.emi}
              onChange={(v) => setState({ ...state, emi: v })}
              min={1}
              decimalScale={2}
              thousandSeparator=","
              description={Number(state.emi) > 0 && owed > 0 ? `${Math.ceil(owed / Number(state.emi))} more months` : undefined}
            />
            <TextInput label="Note" value={state.note} onChange={(e) => setState({ ...state, note: e.currentTarget.value })} />
          </>
        ) : (
          <>
            {action === 'closed' && owed > 0 ? (
              <Alert color="yellow" variant="light">
                {fmtMoney(loan.remaining)} is still owed. Closing stops the deductions for good, so say why (written off, or repaid outside
                payroll).
              </Alert>
            ) : null}
            <TextInput
              label="Reason"
              required={action === 'closed' && owed > 0}
              description={action === 'closed' && owed > 0 ? undefined : 'Optional; kept in the audit log.'}
              value={state.reason}
              onChange={(e) => setState({ ...state, reason: e.currentTarget.value })}
            />
          </>
        )}
        <Text size="xs" c="dimmed">
          If a pay run that is calculated but not locked already takes an instalment, reopen or cancel it first, then calculate it again.
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} color={action === 'closed' ? 'red' : undefined} disabled={invalid} onClick={save}>
            {action === 'emi' ? 'Save' : action === 'paused' ? 'Pause' : action === 'active' ? 'Resume' : 'Close'}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
