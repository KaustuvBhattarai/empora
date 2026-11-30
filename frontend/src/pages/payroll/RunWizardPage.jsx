import { PayrollAttendanceCheck } from '../attendance-tools/PayrollAttendanceCheck';
import {
  Alert,
  Anchor,
  Badge,
  Button,
  Group,
  Modal,
  Paper,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Stepper,
  Table,
  Text,
  TextInput,
  Textarea,
} from '@mantine/core';
import {
  IconAlertCircle,
  IconAlertTriangle,
  IconArrowBackUp,
  IconBan,
  IconCalculator,
  IconCash,
  IconCheck,
  IconChevronLeft,
  IconCircleCheck,
  IconDownload,
  IconFileCheck,
  IconFileUpload,
  IconInfoCircle,
  IconLock,
  IconLockOpen,
  IconPencil,
  IconPlus,
  IconRefresh,
  IconSend,
  IconShieldCheck,
  IconTrash,
} from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { payroll as payApi } from '../../api';
import { ledger as ledgerApi } from '../../api/ledger';
import { compliance } from '../../api/compliance';
import { useAuth } from '../../auth/AuthProvider';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { EmptyState } from '../../components/EmptyState';
import { StatStrip } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { StatusBadge, StatusPill } from '../../components/StatusBadge';
import { bsMonthLabel, fmtAd, fmtMoney, fmtTime } from '../../lib/format';
import { payslipsText, runStateText, runStateTone } from '../../lib/payRuns';
import { paidReference } from '../../lib/payrollReports';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { CalculationErrors } from './CalculationErrors';
import { SalarySheet } from './SalarySheet';
import { YearEndChecks } from './YearEndChecks';
import { DeemedImport } from './DeemedImport';
import { RunTaxPanel } from './RunTaxPanel';
import { RunHolds } from './compliance/RunHolds';
import { SalaryTransferSheet } from './compliance/SalaryTransferSheet';

// Heads the calculation works out itself and never adds a one-time amount to (server: payroll/services.py
// IGNORES_INPUTS), and heads with a formula: an input on them would be ignored, so the server refuses it (B20).
const IGNORES_INPUTS = new Set(['SSF_EE', 'SSF_ER', 'PF_EE', 'PF_ER', 'GRATUITY', 'CIT', 'GROSS', 'TAXABLE', 'TDS', 'SST', 'LOAN']);
const takesInput = (c) => !IGNORES_INPUTS.has(c.code) && !c.formula;

const ORDER = ['draft', 'preflight_failed', 'computed', 'reviewed', 'approved', 'locked', 'disbursed', 'filed'];
const stepOf = (s) => ({ draft: 0, preflight_failed: 0, computed: 2, reviewed: 3, approved: 3, locked: 4, disbursed: 4, filed: 4 })[s] ?? 0;
const RUN_TYPE_LABEL = {
  regular: 'Regular run',
  supplementary: 'Supplementary run',
  arrears: 'Arrears run',
  off_cycle: 'Off-cycle run',
  final_settlement: 'Final settlement',
  bonus: 'Bonus run',
};
const ICON = { size: 16, stroke: 1.6 };
const stamp = (iso) => `${fmtAd(iso)} at ${fmtTime(iso)}`;
const sum = (rows, k) => rows.reduce((a, r) => a + Number(r[k] ?? 0), 0);

/** Compact list of pre-flight findings, one line each with an icon; `actions(item)` adds links or buttons under one. */
function IssueList({ items, kind, actions }) {
  const bad = kind === 'blocker';
  const Icon = bad ? IconAlertCircle : IconAlertTriangle;
  return (
    <Paper withBorder p="md">
      <Group gap={8} mb="xs">
        <Text fw={600} size="sm">
          {bad ? 'Blockers' : 'Warnings'}
        </Text>
        <Text size="sm" c="dimmed" className="num">
          {items.length}
        </Text>
      </Group>
      {items.length === 0 ? (
        <Group gap={8} wrap="nowrap">
          <IconCircleCheck {...ICON} color="var(--hj-ok)" />
          <Text size="sm" c="dimmed">
            {bad ? 'None. You can calculate.' : 'None.'}
          </Text>
        </Group>
      ) : (
        <Stack gap={10}>
          {items.map((b) => (
            <Group key={b.code} gap={8} wrap="nowrap" align="flex-start">
              <Icon {...ICON} color={bad ? 'var(--hj-bad)' : 'var(--hj-warn)'} style={{ flex: 'none', marginTop: 2 }} />
              <div style={{ minWidth: 0 }}>
                <Text size="sm" fw={500}>
                  {b.message}
                </Text>
                {b.count !== undefined || b.employees?.length ? (
                  <Text size="xs" c="dimmed">
                    {b.count !== undefined ? `${b.count} affected` : ''}
                    {b.count !== undefined && b.employees?.length ? ': ' : ''}
                    {b.employees?.length
                      ? `${b.employees.slice(0, 5).join(', ')}${b.employees.length > 5 ? ` and ${b.employees.length - 5} more` : ''}`
                      : ''}
                  </Text>
                ) : null}
                {actions ? actions(b) : null}
              </div>
            </Group>
          ))}
        </Stack>
      )}
    </Paper>
  );
}

function StepNav({ onBack, children }) {
  return (
    <Group justify="space-between" mt="xs">
      {onBack ? (
        <Button variant="subtle" color="gray" leftSection={<IconChevronLeft {...ICON} />} onClick={onBack}>
          Back
        </Button>
      ) : (
        <span />
      )}
      <Group gap="xs" wrap="wrap">
        {children}
      </Group>
    </Group>
  );
}

/** The text an action needs: a reason (required) or a reference (optional). */
function TextActionModal({ action, initial = '', onClose, onSubmit }) {
  const [text, setText] = useState(initial);
  const [busy, setBusy] = useState(false);
  useEffect(() => setText(initial), [action, initial]);
  if (!action) return null;
  const min = action.min ?? 0;
  return (
    <Modal opened onClose={busy ? () => undefined : onClose} title={action.title} centered>
      <Stack>
        <Text size="sm" c="dimmed">
          {action.message}
        </Text>
        <Textarea
          label={action.label}
          description={action.hint}
          value={text}
          onChange={(e) => setText(e.currentTarget.value)}
          autosize
          minRows={2}
          maxLength={action.max ?? 500}
          required={min > 0}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose} disabled={busy}>
            Back
          </Button>
          <Button
            {...(action.color ? { color: action.color } : {})}
            disabled={text.trim().length < min}
            loading={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await onSubmit(text.trim());
                onClose();
              } catch (e) {
                toast.err(e);
              } finally {
                setBusy(false);
              }
            }}
          >
            {action.confirm}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

const REASON = { label: 'Reason', hint: 'At least 5 characters. Kept in the audit log.', min: 5 };
/** Corrections before lock (reason required) and the paid/filed marks after it (reference optional). */
const ACTIONS = {
  reject: {
    ...REASON,
    title: 'Send the run back',
    message:
      'The run goes back to calculated with your reason. Whoever prepares it corrects it and marks it reviewed again, and it comes back for approval.',
    confirm: 'Send back',
    color: 'orange',
    call: (id, t) => payApi.reject(id, t),
    ok: 'Run sent back.',
  },
  reopen: {
    ...REASON,
    title: 'Reopen the approved run',
    message:
      'The approval and its signature are withdrawn and the run goes back to calculated, so it can be corrected and approved again. With separate approval on, you cannot approve it yourself afterwards.',
    confirm: 'Reopen run',
    color: 'orange',
    call: (id, t) => payApi.reopen(id, t),
    ok: 'Run reopened.',
  },
  cancel: {
    ...REASON,
    title: 'Cancel this run',
    message:
      'Its payslips are removed, expense payouts and held pay it included go back to the queue, and holds placed in it are cancelled. A new run can then be created for the period. A locked run can never be cancelled.',
    confirm: 'Cancel run',
    color: 'red',
    call: (id, t) => payApi.cancel(id, t),
    ok: 'Run cancelled.',
  },
  disbursed: {
    title: 'Mark as paid',
    message: 'Records that the net pay of this run has been transferred to employees. Empora does not move any money.',
    label: 'Reference',
    hint: 'Optional: the bank batch or transfer reference.',
    max: 200,
    confirm: 'Mark as paid',
    call: (id, t) => payApi.markDisbursed(id, t || undefined),
    ok: 'Marked as paid.',
  },
  filed: {
    title: 'Mark as filed',
    message: 'Records that the TDS and the SSF or PF contributions of this run have been deposited and filed.',
    label: 'Reference',
    hint: 'Optional: the deposit voucher or filing number.',
    max: 200,
    confirm: 'Mark as filed',
    call: (id, t) => payApi.markFiled(id, t || undefined),
    ok: 'Marked as filed.',
  },
};
const CANCELLABLE = ['draft', 'preflight_failed', 'computed', 'reviewed', 'approved'];
const INPUT_STATUSES = ['draft', 'preflight_failed', 'computed', 'reviewed'];
const AMOUNT = /^\d+(\.\d{1,2})?$/;
const SIGNED_AMOUNT = /^-?\d+(\.\d{1,2})?$/;

export default function RunWizardPage() {
  const { id = '' } = useParams();
  const { hasRole } = useAuth();
  const q = useQuery(() => payApi.run(id), [id]);
  const inputs = useQuery(() => payApi.inputs(id), [id]);
  const [step, setStep] = useState(0);
  // The salary sheet opens sorted by the total clicked; the payslip table can show only flagged rows (audit 03 §4.2 #22).
  const [sheetSort, setSheetSort] = useState('n');
  const [flaggedOnly, setFlaggedOnly] = useState(false);
  const openSheet = (sort) => {
    setSheetSort(sort);
    setStep(4);
  };
  const [pf, setPf] = useState(null);
  const [busy, setBusy] = useState(null);
  const [addInput, setAddInput] = useState(false);
  const [deemedOpen, setDeemedOpen] = useState(false);
  const [inEmp, setInEmp] = useState(null);
  const [inCode, setInCode] = useState('ALLOWANCE');
  const [inAmt, setInAmt] = useState('');
  const [inNote, setInNote] = useState('');
  // Lines the server refused (each with its reason), shown in the input modal until the next try (PS-3).
  const [refused, setRefused] = useState([]);
  const [notes, setNotes] = useState('');
  const [override, setOverride] = useState(false);
  const [overrideReason, setOverrideReason] = useState('');
  const [action, setAction] = useState(null);
  const [editing, setEditing] = useState(null);
  const [editAmt, setEditAmt] = useState('');
  const [editNote, setEditNote] = useState('');
  const [removing, setRemoving] = useState(null);
  // RigoHR's "Check for ABS / UPL till" (AT-4): attendance is locked up to this day; later days are carried.
  const [cutoff, setCutoff] = useState(null);
  const [calcErrors, setCalcErrors] = useState(null);
  const comps = useQuery(() => payApi.components(), []);
  // The heads the chosen employee can take in this run: their salary structure's, less formula and built-in heads.
  const heads = useQuery(() => (inEmp ? payApi.inputHeads(id, inEmp) : Promise.resolve(null)), [id, inEmp]);
  const allowed = heads.data ? new Set(heads.data.codes) : null;
  const lockedAt = q.data?.run?.locked_at ?? null;
  // The bank files saved from the transfer sheet: Mark as paid quotes their names as the reference (PR-4).
  const bankFiles = useQuery(() => (lockedAt ? compliance.bankFiles(id) : Promise.resolve(null)), [id, lockedAt]);
  const run = q.data?.run;
  const period = q.data?.period;
  useEffect(() => {
    if (run) {
      setStep(stepOf(run.status));
      if (run.preflight) setPf(run.preflight);
      setNotes(run.notes ?? '');
    }
  }, [run?.status]); // eslint-disable-line react-hooks/exhaustive-deps -- follow the run's status, not every refresh of it
  if (q.error) return <EmptyState title="Pay run not found" hint={`${q.error} Go back to Pay runs and open it from the list.`} />;
  if (!run || !period) return null;
  const locked = !!run.locked_at;
  const act = async (key, fn, okMsg) => {
    setBusy(key);
    try {
      await fn();
      toast.ok(okMsg);
      await q.reload();
    } catch (e) {
      // A calculation that stopped lists every employee to fix (PP-11).
      if (e?.details?.constraint === 'calculation_errors' && e.details.errors?.length) setCalcErrors(e.details.errors);
      else toast.err(e);
    } finally {
      setBusy(null);
    }
  };
  const totals = run.totals ?? {};
  const varianceRows = run.variance?.byEmployee ?? [];
  const slips = q.data?.payslips ?? [];
  const canCompute = ['draft', 'preflight_failed', 'computed', 'reviewed'].includes(run.status);
  const headcount = totals.headcount ?? String(slips.length);
  const totalGross = totals.gross ?? sum(slips, 'gross');
  const totalTds = totals.tds ?? sum(slips, 'tds');
  const totalNet = totals.net ?? sum(slips, 'net');
  const toSheet = (key, help) =>
    run.computed_at ? { help: `${help} Click to open the salary sheet sorted by it.`, onClick: () => openSheet(key) } : { help };
  const summary = [
    { key: 'n', label: 'Headcount', value: headcount, ...toSheet('n', 'Employees with a payslip in this run.') },
    { key: 'gross', label: 'Gross pay', value: fmtMoney(totalGross), ...toSheet('gross', 'All earnings before deductions.') },
    { key: 'tds', label: 'TDS', value: fmtMoney(totalTds), ...toSheet('tds', 'Income tax withheld this month.') },
    { key: 'net', label: 'Net pay', value: fmtMoney(totalNet), ...toSheet('net', 'What is paid to employees.') },
  ];
  const flaggedCount = slips.filter((x) => (x.flags?.length ?? 0) > 0).length;
  const reviewStatuses = ['reviewed', 'approved', 'locked', 'disbursed', 'filed'];
  const published = slips.length > 0 && slips.every((x) => x.published_at);
  const isHr = hasRole('hr');
  const canCancel = isHr && !locked && CANCELLABLE.includes(run.status);
  const inputsOpen = !locked && INPUT_STATUSES.includes(run.status);
  const compOf = (code) => (comps.data?.components ?? []).find((c) => c.code === code);
  const amountOk = (code, v) => (compOf(code)?.allow_negative ? SIGNED_AMOUNT : AMOUNT).test(v) && Number(v) !== 0;
  const rejection = run.status === 'computed' ? run.params?.rejection : null;
  const header = (
    <PageHeader
      back={{ to: '/payroll', label: 'Pay runs' }}
      title={bsMonthLabel(period.bs_year, period.bs_month)}
      subtitle={`${RUN_TYPE_LABEL[run.run_type] ?? run.run_type.replace(/_/g, ' ')}, ${fmtAd(period.start_ad)} to ${fmtAd(period.end_ad)} (${period.days} days)`}
      actions={
        <Group gap="xs">
          {run.state ? (
            <StatusPill tone={runStateTone(run.state)}>{runStateText(run.state)}</StatusPill>
          ) : (
            <StatusBadge status={run.status} />
          )}
          {payslipsText(run.state) ? <StatusPill tone="neutral">{`Payslips: ${payslipsText(run.state).toLowerCase()}`}</StatusPill> : null}
          {canCancel ? (
            <Button variant="subtle" color="red" size="xs" leftSection={<IconBan {...ICON} />} onClick={() => setAction('cancel')}>
              Cancel run
            </Button>
          ) : null}
        </Group>
      }
    />
  );
  const actionModal = (
    <TextActionModal
      action={action ? ACTIONS[action] : null}
      initial={action === 'disbursed' ? paidReference(bankFiles.data?.files) : ''}
      onClose={() => setAction(null)}
      onSubmit={async (text) => {
        await ACTIONS[action].call(id, text);
        toast.ok(ACTIONS[action].ok);
        await q.reload();
      }}
    />
  );
  if (run.status === 'cancelled') {
    const c = run.params?.cancellation;
    return (
      <Stack gap="lg">
        {header}
        <Alert variant="light" color="gray" icon={<IconBan {...ICON} />} title="This run was cancelled">
          {c ? `Cancelled ${stamp(c.at)}: ${c.reason}` : 'It pays nobody.'} Create a new run for the period from Pay runs if it is still
          needed.
        </Alert>
      </Stack>
    );
  }
  const lockAttendance = async () => {
    setBusy('lock');
    try {
      const r = await payApi.lockAttendance(id, cutoff && cutoff !== period.end_ad ? cutoff : undefined);
      toast.ok(
        `Attendance locked ${r.carried ? `up to ${fmtAd(r.cutoff)}; ${r.carried} later days are carried to the next run` : 'for the period'}.${r.calculatedFirst ? ` ${r.calculatedFirst} ${r.calculatedFirst === 1 ? 'day' : 'days'} without an up-to-date record were calculated first.` : ''}`,
      );
      await q.reload();
    } catch (e) {
      toast.err(e, 'Not locked');
    } finally {
      setBusy(null);
    }
  };
  const fixMissing = async () => {
    setBusy('missing');
    try {
      const r = await payApi.missingDays(id);
      if (r.queued) toast.info(r.message);
      else
        toast.ok(
          `${r.recalculated} ${r.recalculated === 1 ? 'day' : 'days'} calculated.${r.failed ? ` ${r.failed} could not be; check them in Attendance.` : ''}`,
        );
      setPf(await payApi.preflight(id));
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(null);
    }
  };
  const issueActions = (b) => {
    const out = [];
    if (b.to)
      out.push(
        <Anchor key="to" component={Link} to={b.to} size="xs">
          Open the list
        </Anchor>,
      );
    if (b.code === 'unscheduled_days')
      out.push(
        <Anchor key="settings" component={Link} to="/settings?tab=payroll" size="xs">
          Decide in Settings, Payroll
        </Anchor>,
      );
    if (b.code === 'night_premium')
      out.push(
        <Anchor key="night" component={Link} to="/settings?tab=attendance" size="xs">
          Night premium in Settings, Attendance
        </Anchor>,
      );
    if (b.code === 'attendance_days_missing' && b.fixable)
      out.push(
        <Button
          key="fix"
          size="compact-xs"
          variant="light"
          leftSection={<IconRefresh size={14} stroke={1.6} />}
          loading={busy === 'missing'}
          onClick={fixMissing}
        >
          Calculate missing days
        </Button>,
      );
    return out.length ? (
      <Group gap="sm" mt={4}>
        {out}
      </Group>
    ) : null;
  };

  return (
    <Stack gap="lg">
      {header}
      {rejection ? (
        <Alert variant="light" color="orange" icon={<IconArrowBackUp {...ICON} />} title="Sent back by the approver">
          {stamp(rejection.at)}: {rejection.reason}
        </Alert>
      ) : null}

      <Stepper active={step} onStepClick={setStep} allowNextStepsSelect={ORDER.indexOf(run.status) >= 2} size="sm" iconSize={30}>
        <Stepper.Step
          label="Pre-flight"
          description={pf ? (pf.ok ? 'Clear' : `${pf.blockers.length} ${pf.blockers.length === 1 ? 'blocker' : 'blockers'}`) : 'Not run'}
        />
        <Stepper.Step label="Inputs" description={`${inputs.data?.inputs.length ?? 0} items`} />
        <Stepper.Step label="Calculate & review" description={run.computed_at ? `${slips.length} payslips` : undefined} />
        <Stepper.Step label="Approve & lock" description={locked ? 'Locked' : run.approved_at ? 'Approved' : undefined} />
        <Stepper.Step
          label="Salary sheet"
          description={published ? 'Payslips published' : locked ? 'Final' : run.computed_at ? 'Draft' : undefined}
        />
      </Stepper>

      {step === 0 ? (
        <Stack>
          <SectionTitle
            hint="Checks attendance lock, unresolved exceptions, missing bank, PAN and SSF details, joiners and leavers, and unapproved overtime."
            actions={
              <Group gap="xs">
                {period.attendance_locked_at ? (
                  <Group gap={6}>
                    <IconLock {...ICON} color="var(--hj-ok)" />
                    <Text size="sm" c="dimmed">
                      Attendance locked {fmtAd(period.attendance_locked_at.slice(0, 10))}
                      {period.attendance_cutoff && period.attendance_cutoff < period.end_ad
                        ? ` up to ${fmtAd(period.attendance_cutoff)}`
                        : ''}
                    </Text>
                  </Group>
                ) : isHr ? (
                  <Group gap="xs" align="flex-end">
                    <DateField
                      size="xs"
                      aria-label="Check for absence and unpaid leave until"
                      placeholder="Check until"
                      value={cutoff ?? period.end_ad}
                      onChange={(v) => setCutoff(v || null)}
                      minDate={period.start_ad}
                      maxDate={period.end_ad}
                      w={150}
                    />
                    <Button variant="default" leftSection={<IconLock {...ICON} />} loading={busy === 'lock'} onClick={lockAttendance}>
                      Lock attendance
                    </Button>
                  </Group>
                ) : (
                  <Group gap={6}>
                    <IconLockOpen {...ICON} color="var(--hj-warn)" />
                    <Text size="sm" c="dimmed">
                      Attendance not locked yet
                    </Text>
                  </Group>
                )}
                <Button
                  variant={pf?.ok ? 'default' : 'filled'}
                  leftSection={<IconShieldCheck {...ICON} />}
                  loading={busy === 'pf'}
                  onClick={() => act('pf', async () => setPf(await payApi.preflight(id)), 'Pre-flight checks complete.')}
                >
                  {pf ? 'Run checks again' : 'Run checks'}
                </Button>
                <Button component={Link} to={`/payroll/salary-attendance?run=${id}`} variant="subtle">
                  Salary attendance
                </Button>
              </Group>
            }
          >
            Pre-flight checks
          </SectionTitle>
          {pf ? (
            <SimpleGrid cols={{ base: 1, md: 2 }}>
              <IssueList items={pf.blockers} kind="blocker" actions={issueActions} />
              <IssueList items={pf.warnings} kind="warning" actions={issueActions} />
            </SimpleGrid>
          ) : (
            <EmptyState
              compact
              icon={<IconShieldCheck size={20} stroke={1.6} />}
              title="Checks not run yet"
              hint="Run the checks to see anything that would stop this run from calculating correctly."
            />
          )}
          {pf?.yearEnd ? <YearEndChecks yearEnd={pf.yearEnd} /> : null}
          {run.run_type === 'regular' ? <PayrollAttendanceCheck bsYear={period.bs_year} bsMonth={period.bs_month} /> : null}
          <StepNav>
            {pf && !pf.ok && hasRole('hr') && canCompute ? (
              <Button variant="default" color="orange" leftSection={<IconAlertTriangle {...ICON} />} onClick={() => setOverride(true)}>
                Calculate anyway
              </Button>
            ) : null}
            {pf?.ok ? (
              <Button onClick={() => setStep(1)}>Continue to inputs</Button>
            ) : (
              <Button variant="default" disabled>
                Continue to inputs
              </Button>
            )}
          </StepNav>
        </Stack>
      ) : null}

      {step === 1 ? (
        <Stack>
          <SectionTitle
            hint={
              inputsOpen
                ? 'Arrears, allowances, advances and deductions for this period only. Approved overtime is picked up automatically. Inputs can be corrected or removed until the run is approved.'
                : run.status === 'approved'
                  ? 'The run is approved: reopen it (Approve & lock) to change its inputs.'
                  : 'The run is locked: its inputs are final. Correct it with a supplementary or arrears run.'
            }
            actions={
              <Group gap="xs">
                <Button
                  variant="default"
                  leftSection={<IconFileUpload {...ICON} />}
                  disabled={!inputsOpen}
                  onClick={() => setDeemedOpen(true)}
                >
                  Deemed income import
                </Button>
                <Button variant="default" leftSection={<IconPlus {...ICON} />} disabled={!inputsOpen} onClick={() => setAddInput(true)}>
                  Add input
                </Button>
              </Group>
            }
          >
            One-time inputs
          </SectionTitle>
          <DeemedImport
            runId={id}
            opened={deemedOpen}
            onClose={() => setDeemedOpen(false)}
            onDone={() => {
              inputs.reload();
              q.reload();
            }}
          />
          <DataTable
            rows={inputs.data?.inputs ?? []}
            rowKey={(i) => i.id}
            loading={inputs.loading}
            emptyTitle="No one-time inputs"
            emptyHint="Nothing extra this month. Add an earning or deduction if someone needs one, or continue."
            columns={[
              {
                key: 'emp_code',
                header: 'Employee code',
                render: (i) => (
                  <Text size="sm" fw={500}>
                    {i.emp_code}
                  </Text>
                ),
              },
              { key: 'component_code', header: 'Component' },
              { key: 'amount', header: 'Amount', align: 'right', render: (i) => <span className="num">{fmtMoney(i.amount)}</span> },
              {
                key: 'added_by',
                header: 'Added by',
                render: (i) => (
                  <Text size="sm" c="dimmed">
                    {i.added_by ?? ''}
                  </Text>
                ),
              },
              {
                key: 'note',
                header: 'Note',
                render: (i) => (
                  <Text size="sm" c="dimmed">
                    {i.note ?? ''}
                  </Text>
                ),
              },
              ...(inputsOpen
                ? [
                    {
                      key: 'act',
                      header: '',
                      align: 'right',
                      render: (i) => (
                        <Group gap={4} justify="flex-end" wrap="nowrap">
                          <Button
                            size="compact-xs"
                            variant="subtle"
                            leftSection={<IconPencil size={14} stroke={1.6} />}
                            onClick={() => {
                              setEditing(i);
                              setEditAmt(String(i.amount));
                              setEditNote(i.note ?? '');
                            }}
                          >
                            Edit
                          </Button>
                          <Button
                            size="compact-xs"
                            variant="subtle"
                            color="red"
                            leftSection={<IconTrash size={14} stroke={1.6} />}
                            onClick={() => setRemoving(i)}
                          >
                            Remove
                          </Button>
                        </Group>
                      ),
                    },
                  ]
                : []),
            ]}
          />
          <StepNav onBack={() => setStep(0)}>
            <Button onClick={() => setStep(2)}>Continue to review</Button>
          </StepNav>
        </Stack>
      ) : null}

      {step === 2 ? (
        <Stack>
          <SectionTitle
            hint={
              run.computed_at
                ? `Last calculated ${stamp(run.computed_at)}. Flagged rows are highlighted; click a row to open the payslip.`
                : 'Calculate payslips for everyone in this run, then check them before approval.'
            }
            actions={
              <Group gap="xs">
                <Button
                  variant={run.computed_at ? 'default' : 'filled'}
                  leftSection={<IconCalculator {...ICON} />}
                  disabled={!canCompute}
                  loading={busy === 'compute'}
                  onClick={() => act('compute', () => payApi.compute(id), 'Payslips calculated.')}
                >
                  {run.computed_at ? 'Recalculate' : 'Calculate payslips'}
                </Button>
                {run.status === 'computed' ? (
                  <Button
                    leftSection={<IconCheck {...ICON} />}
                    loading={busy === 'review'}
                    onClick={() => act('review', () => payApi.review(id, notes || undefined), 'Marked as reviewed.')}
                  >
                    Mark reviewed
                  </Button>
                ) : null}
              </Group>
            }
          >
            Calculate and review
          </SectionTitle>
          {run.computed_at ? (
            <StatStrip
              stats={[
                { key: 'n', label: 'Payslips', value: headcount, ...toSheet('n', 'Employees with a payslip in this run.') },
                {
                  key: 'flagged',
                  label: 'Flagged',
                  value: flaggedCount,
                  help: 'Payslips with something to check (new joiner, big change, missing attendance, caps). Click to show only these.',
                  ...(flaggedCount ? { onClick: () => setFlaggedOnly((v) => !v), active: flaggedOnly } : {}),
                },
                { key: 'gross', label: 'Gross pay', value: fmtMoney(totalGross), ...toSheet('gross', 'All earnings before deductions.') },
                {
                  key: 'er',
                  label: 'Employer SSF/PF',
                  value: fmtMoney(totals.employerStatutory ?? totals.employer_statutory),
                  ...toSheet('er', "The employer's SSF or PF and gratuity, on top of gross pay."),
                },
                { key: 'tds', label: 'TDS', value: fmtMoney(totalTds), ...toSheet('tds', 'Income tax withheld this month.') },
                { key: 'net', label: 'Net pay', value: fmtMoney(totalNet), ...toSheet('net', 'What is paid to employees.') },
              ]}
            />
          ) : null}
          {run.variance ? (
            <Group gap={6}>
              <IconInfoCircle {...ICON} color="var(--hj-muted)" />
              <Text size="sm" c="dimmed">
                {run.variance.flagged} flagged {run.variance.flagged === 1 ? 'row' : 'rows'} shown first. Previous run net:{' '}
                <span className="num">{fmtMoney(run.variance.previousNet)}</span>
              </Text>
            </Group>
          ) : null}
          {slips.length === 0 ? (
            <EmptyState
              compact
              icon={<IconCalculator size={20} stroke={1.6} />}
              title="Not calculated yet"
              hint="Payslips appear here after you calculate."
            />
          ) : (
            <Paper withBorder style={{ overflow: 'hidden' }}>
              <ScrollArea.Autosize mah="70vh" type="auto">
                <Table stickyHeader miw={820}>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Employee</Table.Th>
                      <Table.Th style={{ textAlign: 'right' }}>Paid days</Table.Th>
                      <Table.Th style={{ textAlign: 'right' }}>Unpaid days</Table.Th>
                      <Table.Th style={{ textAlign: 'right' }}>Gross</Table.Th>
                      <Table.Th style={{ textAlign: 'right' }}>TDS</Table.Th>
                      <Table.Th style={{ textAlign: 'right' }}>Net</Table.Th>
                      <Table.Th style={{ textAlign: 'right' }}>vs last run</Table.Th>
                      <Table.Th>Flags</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {slips
                      .filter((x) => !flaggedOnly || (x.flags?.length ?? 0) > 0)
                      .map((s) => {
                        const flagged = (s.flags?.length ?? 0) > 0;
                        const v = varianceRows.find((x) => x.employeeId === s.employee_id);
                        let delta;
                        if (!v || v.previousNet === null)
                          delta = (
                            <Text size="xs" c="dimmed">
                              New
                            </Text>
                          );
                        else {
                          const d = Number(v.net) - Number(v.previousNet);
                          const p = Number(v.previousNet) ? Math.round((d / Number(v.previousNet)) * 100) : 0;
                          delta = (
                            <Text size="xs" className="num" c={Math.abs(p) > 10 ? 'orange' : 'dimmed'}>
                              {d >= 0 ? '+' : '−'}
                              {Math.abs(p)}%
                            </Text>
                          );
                        }
                        return (
                          <Table.Tr
                            key={s.id}
                            onClick={() => window.open(`/me/payslips/${s.id}`, '_blank')}
                            style={{ cursor: 'pointer', background: flagged ? 'var(--mantine-color-yellow-light)' : undefined }}
                          >
                            <Table.Td>
                              <Text size="sm" fw={500}>
                                {s.name_en}
                              </Text>
                              <Text size="xs" c="dimmed">
                                {s.emp_code}
                              </Text>
                            </Table.Td>
                            <Table.Td ta="right" className="num">
                              {s.paid_days}
                            </Table.Td>
                            <Table.Td ta="right" className="num">
                              {s.lop_days}
                            </Table.Td>
                            <Table.Td ta="right" className="num">
                              {fmtMoney(s.gross, { currency: false })}
                            </Table.Td>
                            <Table.Td ta="right" className="num">
                              {fmtMoney(s.tds, { currency: false })}
                            </Table.Td>
                            <Table.Td ta="right" className="num" fw={600}>
                              {fmtMoney(s.net, { currency: false })}
                            </Table.Td>
                            <Table.Td ta="right">{delta}</Table.Td>
                            <Table.Td>
                              <Group gap={4}>
                                {(s.flags ?? []).map((f) => (
                                  <Badge key={f} size="sm" variant="light" color="orange">
                                    {f}
                                  </Badge>
                                ))}
                              </Group>
                            </Table.Td>
                          </Table.Tr>
                        );
                      })}
                  </Table.Tbody>
                  <Table.Tfoot style={{ borderTop: '1px solid var(--hj-line)' }}>
                    <Table.Tr>
                      <Table.Th>Total ({headcount})</Table.Th>
                      <Table.Th />
                      <Table.Th />
                      <Table.Th ta="right" className="num">
                        {fmtMoney(totalGross, { currency: false })}
                      </Table.Th>
                      <Table.Th ta="right" className="num">
                        {fmtMoney(totalTds, { currency: false })}
                      </Table.Th>
                      <Table.Th ta="right" className="num">
                        {fmtMoney(totalNet, { currency: false })}
                      </Table.Th>
                      <Table.Th />
                      <Table.Th />
                    </Table.Tr>
                  </Table.Tfoot>
                </Table>
              </ScrollArea.Autosize>
            </Paper>
          )}
          {run.computed_at ? (
            <RunTaxPanel
              runId={id}
              canEdit={['draft', 'preflight_failed', 'computed', 'reviewed'].includes(run.status)}
              onChanged={() => {
                inputs.reload();
                q.reload();
              }}
            />
          ) : null}
          {run.computed_at ? (
            <RunHolds runId={id} slips={slips} canHold={['computed', 'reviewed', 'approved', 'locked'].includes(run.status)} />
          ) : null}
          <Textarea
            label="Reviewer notes"
            description={
              run.status === 'computed'
                ? 'Saved when you mark the run reviewed; the approver sees them.'
                : 'Saved with the review. Recalculating and reviewing again replaces them.'
            }
            value={notes}
            onChange={(e) => setNotes(e.currentTarget.value)}
            autosize
            minRows={2}
            readOnly={run.status !== 'computed'}
          />
          <StepNav onBack={() => setStep(1)}>
            {run.computed_at ? (
              <Button variant="default" onClick={() => setStep(4)}>
                Preview salary sheet
              </Button>
            ) : null}
            <Button
              variant={reviewStatuses.includes(run.status) ? 'filled' : 'default'}
              disabled={!reviewStatuses.includes(run.status)}
              onClick={() => setStep(3)}
            >
              Continue to approval
            </Button>
          </StepNav>
        </Stack>
      ) : null}

      {step === 3 ? (
        <Stack>
          <SectionTitle hint="HR signs off the totals, then locks the run. Locking freezes the payslips and makes attendance for the period read-only; later corrections go in a supplementary run.">
            Approve and lock
          </SectionTitle>
          <StatStrip stats={summary} />
          {run.preflight?.yearEnd ? <YearEndChecks yearEnd={run.preflight.yearEnd} /> : null}
          {run.approved_at ? (
            <Alert variant="light" color="green" icon={<IconCircleCheck {...ICON} />} title="Approved">
              Signed {stamp(run.approved_at)}. Signature{' '}
              <Text span ff="monospace" size="xs">
                {run.approval_signature?.slice(0, 20) ?? ''}
              </Text>
            </Alert>
          ) : null}
          {locked ? (
            <Alert variant="light" color="green" icon={<IconLock {...ICON} />} title="Locked">
              Locked {stamp(run.locked_at)}. The salary sheet is final.
            </Alert>
          ) : null}
          {!run.approved_at && run.status !== 'reviewed' ? (
            <Alert variant="light" color="gray" icon={<IconInfoCircle {...ICON} />}>
              Calculate the run and mark it reviewed before approving.
            </Alert>
          ) : null}
          {run.notes && reviewStatuses.includes(run.status) ? (
            <Paper withBorder p="md">
              <Text size="sm" fw={600}>
                Reviewer notes
              </Text>
              <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
                {run.notes}
              </Text>
            </Paper>
          ) : null}
          <StepNav onBack={() => setStep(2)}>
            {run.status === 'reviewed' && isHr ? (
              <Button variant="default" color="orange" leftSection={<IconArrowBackUp {...ICON} />} onClick={() => setAction('reject')}>
                Send back
              </Button>
            ) : null}
            {run.status === 'reviewed' && isHr ? (
              <Button
                leftSection={<IconCheck {...ICON} />}
                loading={busy === 'approve'}
                onClick={() => act('approve', () => payApi.approve(id), 'Run approved.')}
              >
                Approve run
              </Button>
            ) : null}
            {run.status === 'approved' && isHr ? (
              <Button variant="default" leftSection={<IconLockOpen {...ICON} />} onClick={() => setAction('reopen')}>
                Reopen
              </Button>
            ) : null}
            {run.status === 'approved' ? (
              <Button
                leftSection={<IconLock {...ICON} />}
                loading={busy === 'lockrun'}
                onClick={() => act('lockrun', () => payApi.lock(id), 'Run locked. Attendance for the period is now read-only.')}
              >
                Lock run
              </Button>
            ) : null}
            {locked ? <Button onClick={() => setStep(4)}>Continue to salary sheet</Button> : null}
          </StepNav>
        </Stack>
      ) : null}

      {step === 4 ? (
        <Stack>
          <SalarySheet runId={id} version={`${run.status}:${run.computed_at ?? ''}`} sortBy={sheetSort} />
          <Paper withBorder p="md">
            <Group justify="space-between" wrap="wrap" gap="sm">
              <div>
                <Text fw={600} size="sm">
                  Payslips and SSF
                </Text>
                <Text size="sm" c="dimmed">
                  {published
                    ? 'Payslips are published. Employees can see them under Payslips.'
                    : locked
                      ? 'Publish to let each employee see their own payslip. The SSF sheet lists contributions to deposit within 25 days of month end.'
                      : 'Available once the run is locked.'}
                </Text>
              </div>
              <Group gap="xs">
                {/* The SSF deposit sheet of the month (every locked run), in the portal's layout (PR-3). */}
                <Button
                  variant="default"
                  leftSection={<IconFileCheck {...ICON} />}
                  disabled={!locked}
                  component={locked ? Link : undefined}
                  to={locked ? `/payroll/reports?month=${period.bs_year}-${period.bs_month}#retirement-funds` : undefined}
                >
                  SSF sheet
                </Button>
                <Button
                  variant="default"
                  leftSection={<IconDownload {...ICON} />}
                  disabled={!locked}
                  title="The salary journal of this run, by the voucher setting"
                  onClick={() =>
                    ledgerApi
                      .runVoucherCsv(id, `salary-journal-${period.bs_year}-${String(period.bs_month).padStart(2, '0')}.csv`)
                      .catch((e) => toast.err(e))
                  }
                >
                  Voucher
                </Button>
                <Button
                  leftSection={<IconSend {...ICON} />}
                  disabled={!locked || published}
                  loading={busy === 'pub'}
                  onClick={() => act('pub', () => payApi.publish(id), 'Payslips published and employees notified.')}
                >
                  {published ? 'Published' : 'Publish payslips'}
                </Button>
              </Group>
            </Group>
          </Paper>
          {locked ? (
            <Paper withBorder p="md">
              <Stack>
                <div>
                  <Text fw={600} size="sm">
                    Salary transfer
                  </Text>
                  <Text size="sm" c="dimmed">
                    Bank Pay and Cash Pay of this run. Save the bank file for each bank you pay through; Mark as paid quotes the saved
                    files.
                  </Text>
                </div>
                <SalaryTransferSheet runId={id} onSaved={() => bankFiles.reload()} />
              </Stack>
            </Paper>
          ) : null}
          {locked ? (
            <Paper withBorder p="md">
              <Group justify="space-between" wrap="wrap" gap="sm">
                <div>
                  <Text fw={600} size="sm">
                    Payment and filing
                  </Text>
                  <Text size="sm" c="dimmed">
                    {run.status === 'filed'
                      ? `Marked as paid ${stamp(run.disbursed_at)} and filed ${stamp(run.filed_at)}.`
                      : run.status === 'disbursed'
                        ? `Marked as paid ${stamp(run.disbursed_at)}. Mark it filed once TDS and SSF or PF are deposited and filed.`
                        : 'Mark the run as paid once salaries are transferred, then as filed once TDS and SSF or PF are deposited. Empora records the date and your reference; it does not move money.'}
                  </Text>
                </div>
                <Group gap="xs">
                  {run.status === 'locked' && isHr ? (
                    <Button variant="default" leftSection={<IconCash {...ICON} />} onClick={() => setAction('disbursed')}>
                      Mark as paid
                    </Button>
                  ) : null}
                  {run.status === 'disbursed' && isHr ? (
                    <Button variant="default" leftSection={<IconFileCheck {...ICON} />} onClick={() => setAction('filed')}>
                      Mark as filed
                    </Button>
                  ) : null}
                </Group>
              </Group>
            </Paper>
          ) : null}
          <StepNav onBack={() => setStep(3)} />
        </Stack>
      ) : null}

      <Modal opened={override} onClose={() => setOverride(false)} title="Calculate despite blockers" centered>
        <Stack>
          <Text size="sm" c="dimmed">
            Pre-flight found blockers. Calculating anyway is recorded in the audit log with your reason. Fix the underlying data before
            approval.
          </Text>
          <Textarea
            label="Reason"
            description="At least 5 characters."
            value={overrideReason}
            onChange={(e) => setOverrideReason(e.currentTarget.value)}
            autosize
            minRows={2}
            required
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setOverride(false)}>
              Cancel
            </Button>
            <Button
              color="orange"
              disabled={overrideReason.trim().length < 5}
              loading={busy === 'compute'}
              onClick={() =>
                act(
                  'compute',
                  async () => {
                    await payApi.compute(id, overrideReason.trim());
                    setOverride(false);
                    setStep(2);
                  },
                  'Payslips calculated with an override.',
                )
              }
            >
              Calculate anyway
            </Button>
          </Group>
        </Stack>
      </Modal>
      <CalculationErrors errors={calcErrors} onClose={() => setCalcErrors(null)} />
      <Modal opened={addInput} onClose={() => setAddInput(false)} title="Add one-time input" centered>
        <Stack>
          <EmployeePicker value={inEmp} onChange={setInEmp} required />
          <Select
            label="Component"
            value={inCode}
            onChange={(v) => v && setInCode(v)}
            description={heads.data?.reason ? `No heads: ${heads.data.reason}.` : 'Only the heads of this employee’s salary structure.'}
            data={(comps.data?.components ?? [])
              .filter((c) => c.active && c.type !== 'statistical' && takesInput(c) && (!allowed || allowed.has(c.code)))
              .map((c) => ({ value: c.code, label: `${c.code}, ${c.name_en} (${c.type})` }))}
            searchable
          />
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <TextInput
              label="Amount (NPR)"
              description={
                compOf(inCode)?.allow_negative ? 'Up to 2 decimals. A negative amount recovers an overpayment.' : 'Up to 2 decimals.'
              }
              value={inAmt}
              onChange={(e) => setInAmt(e.currentTarget.value)}
              placeholder="0.00"
              required
            />
            <TextInput label="Note" value={inNote} onChange={(e) => setInNote(e.currentTarget.value)} />
          </SimpleGrid>
          {refused.length ? (
            <Paper withBorder p="md">
              <Text size="sm" fw={600} mb={4}>
                Not saved: the calculation would ignore {refused.length === 1 ? 'this line' : 'these lines'}
              </Text>
              <Stack gap={2}>
                {refused.map((r) => (
                  <Text key={`${r.line}-${r.code}`} size="sm" c="dimmed">
                    Line {r.line}, {r.employeeCode ?? 'employee'} {r.code}: {r.reason}
                  </Text>
                ))}
              </Stack>
            </Paper>
          ) : null}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setAddInput(false)}>
              Cancel
            </Button>
            <Button
              disabled={!inEmp || !amountOk(inCode, inAmt) || (allowed && !allowed.has(inCode))}
              onClick={async () => {
                setRefused([]);
                try {
                  await payApi.addInputs(id, [
                    { employeeId: inEmp, componentCode: inCode, amount: inAmt, ...(inNote ? { note: inNote } : {}) },
                  ]);
                  setAddInput(false);
                  setInAmt('');
                  await inputs.reload();
                } catch (e) {
                  if (Array.isArray(e?.details)) setRefused(e.details);
                  else toast.err(e);
                }
              }}
            >
              Add input
            </Button>
          </Group>
        </Stack>
      </Modal>
      <Modal opened={!!editing} onClose={() => setEditing(null)} title="Correct one-time input" centered>
        {editing ? (
          <Stack>
            <Text size="sm" c="dimmed">
              {editing.emp_code}, {editing.component_code}. The change is recorded in the audit log with the amount before it; a reviewed
              run goes back to calculated.
            </Text>
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <TextInput
                label="Amount (NPR)"
                description={compOf(editing.component_code)?.allow_negative ? 'Negative recovers an overpayment.' : 'Up to 2 decimals.'}
                value={editAmt}
                onChange={(e) => setEditAmt(e.currentTarget.value)}
                required
              />
              <TextInput label="Note" value={editNote} onChange={(e) => setEditNote(e.currentTarget.value)} maxLength={200} />
            </SimpleGrid>
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setEditing(null)}>
                Cancel
              </Button>
              <Button
                disabled={!amountOk(editing.component_code, editAmt)}
                loading={busy === 'edit'}
                onClick={() =>
                  act(
                    'edit',
                    async () => {
                      await payApi.updateInput(id, editing.id, { amount: editAmt, note: editNote.trim() || null });
                      setEditing(null);
                      await inputs.reload();
                    },
                    'Input corrected.',
                  )
                }
              >
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>
      <ConfirmDialog
        opened={!!removing}
        title="Remove this input?"
        message={
          removing
            ? `${removing.emp_code}: ${removing.component_code} of ${fmtMoney(removing.amount)} is removed from the run. The removal is recorded in the audit log; recalculate the run afterwards.`
            : ''
        }
        confirmLabel="Remove input"
        onClose={() => setRemoving(null)}
        onConfirm={async () => {
          try {
            await payApi.deleteInput(id, removing.id);
            toast.ok('Input removed.');
            await Promise.all([inputs.reload(), q.reload()]);
          } catch (e) {
            toast.err(e);
          }
        }}
      />
      {actionModal}
    </Stack>
  );
}
