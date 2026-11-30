import {
  Alert,
  Anchor,
  Button,
  Card,
  Group,
  Modal,
  NumberInput,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { IconCirclePlus, IconCoins, IconPlayerPlay, IconPlus, IconReceipt2 } from '@tabler/icons-react';
import { isProjectedBsMonth } from '@/lib/bs-calendar';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { payroll as payApi } from '../../api';
import { BsMonthPicker } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { EmptyState } from '../../components/EmptyState';
import { AddOnPaySheet } from '../../components/pay/AddOnPaySheet';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge, StatusPill } from '../../components/StatusBadge';
import { bsMonthLabel, fmtAd, fmtMoney, safeAdToBs, todayNpt } from '../../lib/format';
import { payslipsText, periodRefusal, runStateText, runStateTone } from '../../lib/payRuns';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

/**
 * A projected BS month (no official source for its length yet, empora/core/bs_months.py): its dates and number of
 * days may still change, so the server wants a reason, kept in the audit log, before it opens a period or a run.
 */
function ProjectedMonthReason({ ym, reason, onReason }) {
  if (!isProjectedBsMonth(ym.year, ym.month)) return null;
  return (
    <Alert color="orange" variant="light" title={`${bsMonthLabel(ym.year, ym.month)} is a projected month`}>
      <Stack gap="xs">
        <Text size="sm">
          No official calendar gives this month&apos;s length yet, so its dates and number of days may change. Payslips will say it is
          projected.
        </Text>
        <Textarea
          label="Why pay it now?"
          description="Kept in the audit log"
          required
          minLength={5}
          maxLength={500}
          autosize
          minRows={2}
          value={reason}
          onChange={(e) => onReason(e.currentTarget.value)}
        />
      </Stack>
    </Alert>
  );
}

const RUN_TYPE_LABEL = {
  regular: 'Regular',
  supplementary: 'Supplementary',
  arrears: 'Arrears',
  off_cycle: 'Off-cycle',
  final_settlement: 'Final settlement',
  bonus: 'Bonus',
};
const runTypeLabel = (s) => RUN_TYPE_LABEL[s] ?? s.replace(/_/g, ' ');

/** Pay runs: pick a fiscal month, create a run, then follow the run's step-by-step flow. */
// Runs paid on top of the month's salary (PS-1): each withholds the tax its own pay causes.
const ADD_ON_RUNS = new Set(['supplementary', 'arrears', 'off_cycle']);
const TAX_RECOVERY = [
  { value: 'policy', label: 'As in Payroll settings' },
  { value: 'distribute', label: 'Distribute now and remaining months' },
  { value: 'full', label: 'Recover in full now' },
];

export default function PayrollHubPage() {
  const nav = useNavigate();
  const periods = useQuery(() => payApi.periods(), []);
  const runs = useQuery(() => payApi.runs(), []);
  const next = useQuery(() => payApi.nextPeriod(), []);
  const [startOpen, setStartOpen] = useState(false);
  const [refusal, setRefusal] = useState(null);
  const bs = safeAdToBs(todayNpt());
  const [ym, setYm] = useState({ year: bs?.year ?? 2083, month: bs?.month ?? 1 });
  const [open, setOpen] = useState(false);
  const [runType, setRunType] = useState('regular');
  const [refRun, setRefRun] = useState(null);
  const [emp, setEmp] = useState(null);
  const [noticePay, setNoticePay] = useState('');
  const [taxRecovery, setTaxRecovery] = useState('policy');
  const [busy, setBusy] = useState(false);
  const [bonus, setBonus] = useState(false);
  const [addOn, setAddOn] = useState(false);
  const [profit, setProfit] = useState(0);
  const [fy, setFy] = useState(bs ? (bs.month >= 4 ? bs.year : bs.year - 1) - 1 : 2082);
  const [projectedWhy, setProjectedWhy] = useState('');
  const projected = isProjectedBsMonth(ym.year, ym.month);
  const override = projected ? { reason: projectedWhy.trim() } : undefined;
  const overrideMissing = projected && projectedWhy.trim().length < 5;
  const rows = runs.data?.runs ?? [];
  const lockedRuns = rows.filter((r) => r.locked_at);
  const createRun = async () => {
    setBusy(true);
    try {
      const p = await payApi.createPeriod(ym.year, ym.month, override);
      const r = await payApi.createRun({
        periodId: p.period.id,
        runType,
        ...(override ? { projectedOverride: override } : {}),
        ...(refRun ? { referencesRunId: refRun } : {}),
        ...(emp ? { employeeIds: [emp] } : {}),
        ...(noticePay ? { noticePay } : {}),
        ...(ADD_ON_RUNS.has(runType) && taxRecovery !== 'policy' ? { taxRecovery } : {}),
      });
      toast.ok('Pay run created. Start with the pre-flight checks.');
      setOpen(false);
      nav(`/payroll/runs/${r.id}`);
    } catch (e) {
      const why = periodRefusal(e);
      if (why) setRefusal(why);
      else toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  // Rigo's "Start New Period": the next month's regular run, once the month before it is closed.
  const startNext = async () => {
    const n = next.data;
    try {
      const p = await payApi.createPeriod(n.bsYear, n.bsMonth);
      const r = await payApi.createRun({ periodId: p.period.id, runType: 'regular' });
      toast.ok(`${n.label} started. Begin with the pre-flight checks.`);
      nav(`/payroll/runs/${r.id}`);
    } catch (e) {
      toast.err(e);
      next.reload();
    }
  };
  const openNew = () => {
    if (next.data) setYm({ year: next.data.bsYear, month: next.data.bsMonth });
    setRefusal(null);
    setOpen(true);
  };
  const createBonus = async () => {
    setBusy(true);
    try {
      const p = await payApi.createPeriod(ym.year, ym.month, override);
      const r = await payApi.bonusRun({
        periodId: p.period.id,
        fiscalYearStart: Number(fy),
        netProfit: String(profit),
        ...(override ? { projectedOverride: override } : {}),
        ...(taxRecovery !== 'policy' ? { taxRecovery } : {}),
      });
      toast.ok(`Bonus run created with a pool of ${fmtMoney(r.pool)}.`);
      setBonus(false);
      nav(`/payroll/runs/${r.id}`);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const periodCount = periods.data?.periods.length ?? 0;
  const empty = !runs.loading && !runs.error && rows.length === 0;

  return (
    <Stack gap="lg">
      <PageHeader
        title="Pay runs"
        subtitle="Each run moves through pre-flight, inputs, review, HR approval and lock, then gives you the salary sheet. Locked runs never change; corrections go in a supplementary run."
        actions={
          <>
            <Button variant="default" leftSection={<IconCoins size={16} stroke={1.6} />} onClick={() => setBonus(true)}>
              Bonus run
            </Button>
            <Button variant="default" leftSection={<IconCirclePlus size={16} stroke={1.6} />} onClick={() => setAddOn(true)}>
              New add-on pay
            </Button>
            <Button variant={next.data?.ready ? 'default' : 'filled'} leftSection={<IconPlus size={16} stroke={1.6} />} onClick={openNew}>
              New pay run
            </Button>
          </>
        }
      />

      {next.data ? (
        <Card withBorder padding="md">
          <Group justify="space-between" wrap="wrap" gap="sm">
            <Stack gap={2}>
              <Text fw={600}>{next.data.ready ? `Next: ${next.data.label}` : `Open period: ${next.data.label}`}</Text>
              <Text size="sm" c="dimmed">
                {next.data.reason}
              </Text>
            </Stack>
            {next.data.ready ? (
              <Button leftSection={<IconPlayerPlay size={16} stroke={1.6} />} onClick={() => setStartOpen(true)}>
                Start {next.data.label}
              </Button>
            ) : next.data.runId ? (
              <Button variant="default" onClick={() => nav(`/payroll/runs/${next.data.runId}`)}>
                Open {next.data.label}
              </Button>
            ) : null}
          </Group>
        </Card>
      ) : null}

      {empty ? (
        <EmptyState
          icon={<IconReceipt2 size={20} stroke={1.6} />}
          title="No pay runs yet"
          hint="A pay run calculates every employee's payslip for one month from their salary structure and locked attendance. Once approved and locked, it produces the salary sheet and the SSF sheet, and employees can see their payslips."
          action={{ label: 'Create your first pay run', onClick: openNew }}
        />
      ) : (
        <DataTable
          rows={rows}
          rowKey={(r) => r.id}
          loading={runs.loading}
          error={runs.error}
          onRowClick={(r) => nav(`/payroll/runs/${r.id}`)}
          columns={[
            {
              key: 'period',
              header: 'Period',
              render: (r) => (
                <Text size="sm" fw={500}>
                  {bsMonthLabel(r.bs_year ?? 0, r.bs_month ?? 1)}
                </Text>
              ),
            },
            {
              key: 'type',
              header: 'Run type',
              // An add-on shows its own name ("Dashain Bonus") above its type (PP-15).
              render: (r) =>
                r.name ? (
                  <Stack gap={0}>
                    <Text size="sm">{r.name}</Text>
                    <Text size="xs" c="dimmed">
                      {runTypeLabel(r.run_type)}
                    </Text>
                  </Stack>
                ) : (
                  <Text size="sm" c="dimmed">
                    {runTypeLabel(r.run_type)}
                  </Text>
                ),
            },
            {
              key: 'status',
              header: 'Status',
              render: (r) =>
                r.state ? <StatusPill tone={runStateTone(r.state)}>{runStateText(r.state)}</StatusPill> : <StatusBadge status={r.status} />,
            },
            {
              key: 'payslips',
              header: 'Payslips',
              render: (r) => (
                <Text size="sm" c="dimmed">
                  {payslipsText(r.state) ?? '—'}
                </Text>
              ),
            },
            { key: 'n', header: 'Headcount', align: 'right', render: (r) => <span className="num">{r.totals?.headcount ?? '—'}</span> },
            {
              key: 'gross',
              header: 'Gross',
              align: 'right',
              render: (r) => <span className="num">{r.totals?.gross ? fmtMoney(r.totals.gross) : '—'}</span>,
            },
            {
              key: 'net',
              header: 'Net',
              align: 'right',
              render: (r) => (
                <span className="num" style={{ fontWeight: 500 }}>
                  {r.totals?.net ? fmtMoney(r.totals.net) : '—'}
                </span>
              ),
            },
            {
              key: 'when',
              header: 'Created',
              render: (r) => (
                <Text size="sm" c="dimmed">
                  {fmtAd(r.created_at)}
                </Text>
              ),
            },
          ]}
        />
      )}
      {periodCount > 0 ? (
        <Text size="xs" c="dimmed">
          {periodCount} pay {periodCount === 1 ? 'period' : 'periods'} opened so far.
        </Text>
      ) : null}

      <Modal opened={open} onClose={() => setOpen(false)} title="New pay run" centered>
        <Stack>
          <BsMonthPicker
            label="Pay period"
            value={ym}
            onChange={(v) => {
              setYm(v);
              setRefusal(null);
            }}
          />
          <ProjectedMonthReason ym={ym} reason={projectedWhy} onReason={setProjectedWhy} />
          {refusal ? (
            <Alert color="orange" variant="light" title="This month cannot be started yet">
              <Stack gap={4}>
                <Text size="sm">{refusal.message}</Text>
                {refusal.runId ? (
                  <Anchor size="sm" onClick={() => nav(`/payroll/runs/${refusal.runId}`)}>
                    Open {bsMonthLabel(refusal.bsYear, refusal.bsMonth)}
                  </Anchor>
                ) : null}
              </Stack>
            </Alert>
          ) : null}
          <Select
            label="Run type"
            value={runType}
            onChange={(v) => v && setRunType(v)}
            allowDeselect={false}
            data={[
              { value: 'regular', label: 'Regular monthly' },
              { value: 'supplementary', label: 'Supplementary (correction after lock)' },
              { value: 'arrears', label: 'Arrears (salary change in a locked period)' },
              { value: 'off_cycle', label: 'Off-cycle' },
              { value: 'final_settlement', label: 'Final settlement (one employee)' },
            ]}
          />
          {runType === 'arrears' || runType === 'supplementary' ? (
            <Select
              label="Corrects locked run"
              description="The locked run this one adjusts."
              value={refRun}
              onChange={setRefRun}
              data={lockedRuns.map((r) => ({
                value: r.id,
                label: `${bsMonthLabel(r.bs_year ?? 0, r.bs_month ?? 1)}, ${r.name ?? runTypeLabel(r.run_type).toLowerCase()}`,
              }))}
              required={runType === 'arrears'}
            />
          ) : null}
          {ADD_ON_RUNS.has(runType) ? (
            <Select
              label="Income tax on this payment"
              description="The run withholds only the tax its own pay causes, never a share of the salary's tax."
              value={taxRecovery}
              onChange={(v) => v && setTaxRecovery(v)}
              allowDeselect={false}
              data={TAX_RECOVERY}
            />
          ) : null}
          {runType === 'final_settlement' ? (
            <>
              <EmployeePicker value={emp} onChange={setEmp} status="all" required />
              <TextInput
                label="Notice pay (NPR)"
                description="Positive to pay, negative to deduct."
                value={noticePay}
                onChange={(e) => setNoticePay(e.currentTarget.value)}
                placeholder="0.00"
              />
            </>
          ) : null}
          <Group justify="flex-end" mt="xs">
            <Button variant="default" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button loading={busy} onClick={createRun} disabled={overrideMissing}>
              Create pay run
            </Button>
          </Group>
        </Stack>
      </Modal>

      <ConfirmDialog
        opened={startOpen}
        title={next.data ? `Start ${next.data.label}` : 'Start the next month'}
        message={
          next.data
            ? `This opens ${next.data.label} and creates its regular pay run. You then check the pre-flight, enter the month's inputs and calculate.`
            : ''
        }
        confirmLabel="Start"
        color="blue"
        onConfirm={startNext}
        onClose={() => setStartOpen(false)}
      />

      <AddOnPaySheet
        opened={addOn}
        onClose={() => setAddOn(false)}
        ym={ym}
        onYm={setYm}
        override={override}
        overrideMissing={overrideMissing}
        projectedSlot={<ProjectedMonthReason ym={ym} reason={projectedWhy} onReason={setProjectedWhy} />}
      />

      <Modal opened={bonus} onClose={() => setBonus(false)} title="Bonus run" centered>
        <Stack>
          <Text size="sm" c="dimmed">
            The pool is 10% of assessed net profit, shared in proportion to wages. Each share is capped at 8 months' pay (for pay up to
            39,100) or 6 months'. Employees qualify after working at least half the fiscal year (Bonus Act, sections 5 to 7).
          </Text>
          <BsMonthPicker label="Pay period" value={ym} onChange={setYm} />
          <ProjectedMonthReason ym={ym} reason={projectedWhy} onReason={setProjectedWhy} />
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <NumberInput label="Fiscal year start" description="Nepali year, e.g. 2082" value={fy} onChange={setFy} />
            <NumberInput label="Assessed net profit (NPR)" value={profit} onChange={setProfit} thousandSeparator="," min={0} />
          </SimpleGrid>
          <Select
            label="Income tax on this payment"
            description="The run withholds only the tax its own pay causes, never a share of the salary's tax."
            value={taxRecovery}
            onChange={(v) => v && setTaxRecovery(v)}
            allowDeselect={false}
            data={TAX_RECOVERY}
          />
          <Group justify="flex-end" mt="xs">
            <Button variant="default" onClick={() => setBonus(false)}>
              Cancel
            </Button>
            <Button loading={busy} onClick={createBonus} disabled={overrideMissing}>
              Create bonus run
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
