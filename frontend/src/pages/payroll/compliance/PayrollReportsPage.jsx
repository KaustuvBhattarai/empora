import {
  Alert,
  Button,
  Group,
  Paper,
  ScrollArea,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
} from '@mantine/core';
import { IconDownload, IconFileCertificate, IconInfoCircle } from '@tabler/icons-react';
import { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { leave as leaveApi, payroll as payApi } from '../../../api';
import { compliance } from '../../../api/compliance';
import { BsMonthPicker, DateField } from '../../../components/BsDatePicker';
import { EmployeePicker } from '../../../components/EmployeePicker';
import { EmptyState } from '../../../components/EmptyState';
import { StatStrip } from '../../../components/Kpi';
import { PageHeader } from '../../../components/PageHeader';
import { bsMonthLabel, fmtMoney, safeAdToBs, todayNpt } from '../../../lib/format';
import { toast } from '../../../lib/toast';
import { useQuery } from '../../../lib/useQuery';

const ICON = { size: 16, stroke: 1.6 };
const MONEY_KEYS =
  /^(gross|taxable|sst|incomeTax|tds|SSF_EE|SSF_ER|PF_EE|PF_ER|GRATUITY|CIT|ssfTotal|pfTotal|retirementEmployee|retirementEmployer|taxableAfterDeductions|annualTax|balance|previousNet|net|difference|dailyRate|amount|salary|yearEndAmount|exitAmount)$/;
// Rates, not amounts: no total.
const NO_TOTAL = new Set(['dailyRate', 'percent', 'salary']);
const DAY_KEYS = new Set(['balanceDays', 'yearEndDays', 'exitDays', 'leaveDays', 'encashedDays']);
// Days as typed (12, 12.5), a blank as a dash.
const fmtDays = (v) => (v === '' || v === null || v === undefined ? '—' : String(Number(v)));

/** A report table: money columns right-aligned, totals for money columns at the bottom. `blank` shows for an empty
 * money cell (a dash where the figure does not apply). */
function ReportTable({ result, empty, blank = '', onRow }) {
  if (!result) return null;
  if (!result.rows.length) return <EmptyState compact title={empty} />;
  const cols = result.columns.filter((c) => c.key !== 'employeeId');
  // A report may mark its own money columns (the settlement sheet's heads are named after the company's components).
  const marked = new Set(result.columns.filter((c) => c.money).map((c) => c.key));
  const money = (k) => MONEY_KEYS.test(k) || marked.has(k);
  const right = (k) => money(k) || DAY_KEYS.has(k);
  const cell = (r, k) => {
    if (DAY_KEYS.has(k)) return fmtDays(r[k]);
    if (!money(k)) return r[k];
    return r[k] === '' || r[k] === null || r[k] === undefined ? blank : fmtMoney(r[k], { currency: false });
  };
  return (
    <Paper withBorder style={{ overflow: 'hidden' }}>
      <ScrollArea type="auto">
        <Table striped miw={Math.min(1400, cols.length * 130)} stickyHeader>
          <Table.Thead>
            <Table.Tr>
              {cols.map((c) => (
                <Table.Th key={c.key} style={{ textAlign: right(c.key) ? 'right' : 'left', whiteSpace: 'nowrap' }}>
                  {c.header}
                </Table.Th>
              ))}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {result.rows.map((r, i) => (
              <Table.Tr key={i} onClick={onRow ? () => onRow(r) : undefined} style={onRow ? { cursor: 'pointer' } : undefined}>
                {cols.map((c) => (
                  <Table.Td key={c.key} ta={right(c.key) ? 'right' : 'left'} className={right(c.key) ? 'num' : undefined}>
                    {cell(r, c.key)}
                  </Table.Td>
                ))}
              </Table.Tr>
            ))}
          </Table.Tbody>
          <Table.Tfoot>
            <Table.Tr>
              {cols.map((c, i) => (
                <Table.Th key={c.key} ta={money(c.key) ? 'right' : 'left'} className="num">
                  {i === 0
                    ? `Total (${result.rows.length})`
                    : money(c.key) && !NO_TOTAL.has(c.key)
                      ? fmtMoney(
                          result.rows.reduce((a, r) => a + Number(r[c.key] || 0), 0),
                          { currency: false },
                        )
                      : ''}
                </Table.Th>
              ))}
            </Table.Tr>
          </Table.Tfoot>
        </Table>
      </ScrollArea>
    </Paper>
  );
}

function MonthReport({ kind }) {
  const bs = safeAdToBs(todayNpt());
  const [m, setM] = useState({ year: bs?.year ?? 2083, month: bs ? (bs.month === 1 ? 12 : bs.month - 1) : 5 });
  const q = useQuery(
    () => (kind === 'tax' ? compliance.taxDeposit(m.year, m.month) : compliance.retirementDeposit(m.year, m.month)),
    [kind, m.year, m.month],
  );
  const report = kind === 'tax' ? 'tax-deposit' : 'retirement-deposit';
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <BsMonthPicker label="Pay month" value={m} onChange={setM} />
        <Button
          variant="default"
          leftSection={<IconDownload {...ICON} />}
          onClick={() => compliance.monthCsv(report, m.year, m.month).catch((e) => toast.err(e))}
        >
          Download CSV
        </Button>
      </Group>
      <Text size="sm" c="dimmed">
        {kind === 'tax'
          ? 'Tax withheld from every locked run of the month, split into social security tax (the 1% band) and income tax. Deposit with the tax office within 25 days of month end. The CSV includes full PANs.'
          : 'SSF, provident fund, gratuity and CIT for every locked run of the month, to deposit with each fund (SSF within 25 days of month end).'}
      </Text>
      {q.error ? (
        <Alert color="red" variant="light">
          {q.error}
        </Alert>
      ) : (
        <ReportTable result={q.data} empty={`No locked payslips for ${bsMonthLabel(m.year, m.month)}`} />
      )}
    </Stack>
  );
}

function VarianceReport() {
  const runs = useQuery(() => payApi.runs(), []);
  const regular = (runs.data?.runs ?? []).filter((r) => r.run_type === 'regular' && r.computed_at);
  const [runId, setRunId] = useState(null);
  const id = runId ?? regular[0]?.id ?? null;
  const q = useQuery(() => (id ? compliance.variance(id) : Promise.resolve(null)), [id]);
  const label = (r) =>
    `${r.bs_year && r.bs_month ? bsMonthLabel(r.bs_year, r.bs_month) : r.created_at.slice(0, 10)}${r.locked_at ? '' : ' (not locked)'}`;
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <Select
          label="Pay run"
          value={id}
          onChange={setRunId}
          data={regular.map((r) => ({ value: r.id, label: label(r) }))}
          w={260}
          allowDeselect={false}
        />
        {id ? (
          <Button
            variant="default"
            leftSection={<IconDownload {...ICON} />}
            onClick={() => compliance.varianceCsv(id).catch((e) => toast.err(e))}
          >
            Download CSV
          </Button>
        ) : null}
      </Group>
      <Text size="sm" c="dimmed">
        {q.data?.previous
          ? `Each person's net pay against ${bsMonthLabel(q.data.previous.bsYear, q.data.previous.bsMonth)}, biggest changes first, with the likely reasons.`
          : 'No earlier locked regular run to compare with yet.'}
      </Text>
      {!regular.length ? (
        <EmptyState compact title="No regular pay runs yet" />
      ) : q.data ? (
        <ReportTable
          empty="No payslips in this run"
          result={{
            columns: [
              { key: 'empCode', header: 'Code' },
              { key: 'name', header: 'Name' },
              { key: 'previousNet', header: 'Previous net' },
              { key: 'net', header: 'Net' },
              { key: 'difference', header: 'Difference' },
              { key: 'percent', header: 'Change %' },
              { key: 'reasons', header: 'Why' },
            ],
            rows: q.data.rows,
          }}
        />
      ) : null}
    </Stack>
  );
}

/** Encashable leave types, for the report pickers. */
function useLeaveTypes() {
  const q = useQuery(() => leaveApi.types(), []);
  const list = Array.isArray(q.data) ? q.data : (q.data?.types ?? []);
  return list.filter((t) => t.encashable).map((t) => ({ value: t.id, label: t.name_en }));
}

function LiabilityReport() {
  const [asOf, setAsOf] = useState(todayNpt());
  const [leaveTypeId, setLeaveTypeId] = useState(null);
  const types = useLeaveTypes();
  const query = { asOf, leaveTypeId: leaveTypeId ?? undefined };
  const q = useQuery(() => compliance.leaveLiability(query), [asOf, leaveTypeId]);
  // A department's total shows that department's rows; the total shows everyone (audit 03 §4.2 #25).
  const [dept, setDept] = useState(null);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <Group align="flex-end" wrap="wrap">
          <DateField label="As of" value={asOf} onChange={(v) => v && setAsOf(v)} w={200} />
          <Select
            label="Leave"
            placeholder="All encashable leave"
            clearable
            data={types}
            value={leaveTypeId}
            onChange={setLeaveTypeId}
            w={220}
          />
        </Group>
        <Button
          variant="default"
          leftSection={<IconDownload {...ICON} />}
          onClick={() => compliance.leaveLiabilityCsv(query).catch((e) => toast.err(e))}
        >
          Download CSV
        </Button>
      </Group>
      <Text size="sm" c="dimmed">
        What unused encashable leave would cost: days × basic salary ÷ {q.data?.divisor ?? 'the encashment divisor'} (Payroll settings).
        Year end pays what the leave rules encash then, after carry forward; on exit pays up to the limit on leaving. A dash means the leave
        is not paid out at year end. Overdrawn balances are recovered, so they count against the total.
      </Text>
      {q.data ? (
        <StatStrip
          stats={[
            {
              key: 't',
              label: 'On exit',
              value: fmtMoney(q.data.total, { decimals: 0 }),
              help: 'What all encashable leave would cost if everyone left on this date. Click to show every department.',
              onClick: () => setDept(null),
              active: dept === null,
            },
            {
              key: 'ye',
              label: 'At year end',
              value: fmtMoney(q.data.totalYearEnd, { decimals: 0 }),
              help: 'What the year-end encashment would pay for these balances.',
            },
            ...q.data.byDepartment.slice(0, 2).map((d) => ({
              key: d.department,
              label: d.department,
              value: fmtMoney(d.amount, { decimals: 0 }),
              help: `On exit, for ${d.department}. Click to show only its balances.`,
              onClick: () => setDept(dept === d.department ? null : d.department),
              active: dept === d.department,
            })),
          ]}
        />
      ) : null}
      {q.error ? (
        <Alert color="red" variant="light">
          {q.error}
        </Alert>
      ) : null}
      {q.data ? (
        <ReportTable
          empty="No encashable leave balances"
          blank="—"
          result={{
            columns: [
              { key: 'name', header: 'Name' },
              { key: 'empCode', header: 'Code' },
              { key: 'department', header: 'Department' },
              { key: 'leaveType', header: 'Leave' },
              { key: 'salary', header: 'Salary for leave encashment' },
              { key: 'balanceDays', header: 'Balance' },
              { key: 'yearEndDays', header: 'Encashable days (year end)' },
              { key: 'exitDays', header: 'Encashable days (on exit)' },
              { key: 'yearEndAmount', header: 'Estimated pay (year end)' },
              { key: 'exitAmount', header: 'Estimated pay (on exit)' },
            ],
            rows: (dept === null ? q.data.rows : q.data.rows.filter((r) => r.department === dept)).map((r) => ({
              ...r,
              balanceDays: r.balance,
            })),
          }}
        />
      ) : null}
    </Stack>
  );
}

/** RigoHR's Retirement Settlement Sheet (PR-8): every final settlement locked in a range of pay months. */
function SettlementsReport() {
  const bs = safeAdToBs(todayNpt());
  const now = { year: bs?.year ?? 2083, month: bs?.month ?? 4 };
  const [from, setFrom] = useState({ year: now.month >= 4 ? now.year : now.year - 1, month: 4 });
  const [to, setTo] = useState(now);
  const ym = (m) => `${m.year}-${String(m.month).padStart(2, '0')}`;
  const query = { from: ym(from), to: ym(to) };
  const q = useQuery(() => compliance.settlements(query), [query.from, query.to]);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <Group align="flex-end" wrap="wrap">
          <BsMonthPicker label="From" value={from} onChange={setFrom} />
          <BsMonthPicker label="To" value={to} onChange={setTo} />
        </Group>
        <Button
          variant="default"
          leftSection={<IconDownload {...ICON} />}
          onClick={() => compliance.settlementsCsv(query).catch((e) => toast.err(e))}
        >
          Download CSV
        </Button>
      </Group>
      <Text size="sm" c="dimmed">
        Final settlements of people who left, from locked settlement runs, newest exit first. Leave encashment on exit matches the Leave
        encashed report; a loan the settlement could not recover in full is flagged. Open a row for its payslip. The CSV has full account
        numbers.
      </Text>
      {q.error ? (
        <Alert color="red" variant="light">
          {q.error}
        </Alert>
      ) : (
        <ReportTable
          result={q.data}
          blank="—"
          empty="No final settlements locked in these months"
          onRow={(r) => r.payslipId && window.open(`/me/payslips/${r.payslipId}`, '_blank', 'noopener')}
        />
      )}
    </Stack>
  );
}

const BS_MONTHS = ['Shrawan', 'Bhadra', 'Ashwin', 'Kartik', 'Mangsir', 'Poush', 'Magh', 'Falgun', 'Chaitra', 'Baisakh', 'Jestha', 'Ashadh'];

/** RigoHR's Leave Encashment Details: what locked settlements paid for leave, per type. */
function EncashedReport({ fy, setFy, fyOptions }) {
  const [month, setMonth] = useState(null);
  const [leaveTypeId, setLeaveTypeId] = useState(null);
  const types = useLeaveTypes();
  // Months run Shrawan (4) to Ashadh (3) of the next BS year.
  const pick = month ? Number(month) : null;
  const query = {
    bsYear: pick && pick < 4 ? fy + 1 : fy,
    bsMonth: pick ?? undefined,
    leaveTypeId: leaveTypeId ?? undefined,
  };
  const q = useQuery(() => compliance.leaveEncashments(query), [fy, month, leaveTypeId]);
  const monthOptions = BS_MONTHS.map((label, i) => ({ value: String(((i + 3) % 12) + 1), label }));
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <Group align="flex-end" wrap="wrap">
          <Select
            label="Fiscal year"
            data={fyOptions}
            value={String(fy)}
            onChange={(v) => v && setFy(Number(v))}
            allowDeselect={false}
            w={150}
          />
          <Select label="Payment month" placeholder="Whole year" clearable data={monthOptions} value={month} onChange={setMonth} w={170} />
          <Select
            label="Leave"
            placeholder="All encashable leave"
            clearable
            data={types}
            value={leaveTypeId}
            onChange={setLeaveTypeId}
            w={220}
          />
        </Group>
        <Button
          variant="default"
          leftSection={<IconDownload {...ICON} />}
          onClick={() => compliance.leaveEncashmentsCsv(query).catch((e) => toast.err(e))}
        >
          Download CSV
        </Button>
      </Group>
      <Text size="sm" c="dimmed">
        Leave paid out by locked final settlements, per leave type. The amounts add up to each payslip's leave encashment line.
      </Text>
      {q.error ? (
        <Alert color="red" variant="light">
          {q.error}
        </Alert>
      ) : (
        <ReportTable result={q.data} empty="No leave encashed in this period" />
      )}
    </Stack>
  );
}

function AnnualReport({ fy, setFy, fyOptions }) {
  const q = useQuery(() => compliance.annualTax(fy), [fy]);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <Select
          label="Fiscal year"
          value={String(fy)}
          onChange={(v) => v && setFy(Number(v))}
          data={fyOptions}
          allowDeselect={false}
          w={160}
        />
        <Button
          variant="default"
          leftSection={<IconDownload {...ICON} />}
          onClick={() => compliance.annualTaxCsv(fy).catch((e) => toast.err(e))}
        >
          Download CSV
        </Button>
      </Group>
      <Text size="sm" c="dimmed">
        Remuneration, retirement contributions, tax liability and tax deducted for everyone paid in the year, including opening balances.
        Until Ashadh is paid, the liability is the projection from the latest payslip.
      </Text>
      <ReportTable result={q.data} empty="No locked payslips in this fiscal year" />
    </Stack>
  );
}

function Certificates({ fy, setFy, fyOptions }) {
  const [emp, setEmp] = useState(null);
  const [purpose, setPurpose] = useState('');
  const open = (kind) => emp && window.open(compliance.certificateUrl(emp, kind, fy, purpose.trim() || undefined), '_blank', 'noopener');
  return (
    <Paper withBorder p="lg">
      <SimpleGrid cols={{ base: 1, sm: 3 }}>
        <EmployeePicker value={emp} onChange={setEmp} status="all" />
        <Select label="Fiscal year" value={String(fy)} onChange={(v) => v && setFy(Number(v))} data={fyOptions} allowDeselect={false} />
        <TextInput
          label="Purpose (salary certificate)"
          value={purpose}
          onChange={(e) => setPurpose(e.currentTarget.value)}
          placeholder="e.g. Bank loan"
          maxLength={120}
        />
      </SimpleGrid>
      <Group mt="md" gap="xs">
        <Button leftSection={<IconFileCertificate {...ICON} />} disabled={!emp} onClick={() => open('tax')}>
          Tax certificate
        </Button>
        <Button variant="default" leftSection={<IconFileCertificate {...ICON} />} disabled={!emp} onClick={() => open('salary')}>
          Salary certificate
        </Button>
      </Group>
      <Text size="xs" c="dimmed" mt="sm">
        Opens a printable page. Employees can open their own certificates from Payslips. Every certificate HR opens is recorded in the audit
        log.
      </Text>
    </Paper>
  );
}

// Each tab has an address (/payroll/reports#annual-tax), so the menu can open one report directly.
const TAB_HASH = {
  tax: 'tax-deposit',
  funds: 'retirement-funds',
  variance: 'pay-variance',
  liability: 'leave-liability',
  encashed: 'leave-encashments',
  settlements: 'settlements',
  annual: 'annual-tax',
  certs: 'certificates',
};
const HASH_TAB = Object.fromEntries(Object.entries(TAB_HASH).map(([k, v]) => [v, k]));

/** HR: statutory and payroll reports (no bank sheet or accounting journal; HR runs payroll alone). */
export default function PayrollReportsPage() {
  const loc = useLocation();
  const navigate = useNavigate();
  const kind = HASH_TAB[loc.hash.slice(1)] ?? 'tax';
  const setKind = (v) => navigate({ pathname: loc.pathname, search: loc.search, hash: TAB_HASH[v] }, { replace: true });
  const bs = safeAdToBs(todayNpt());
  const curFy = bs ? (bs.month >= 4 ? bs.year : bs.year - 1) : 2083;
  const [fy, setFy] = useState(curFy);
  const fyOptions = [curFy - 2, curFy - 1, curFy].map((y) => ({ value: String(y), label: `FY ${y}/${String(y + 1).slice(-2)}` }));
  return (
    <Stack gap="lg">
      <PageHeader
        title="Payroll reports"
        subtitle="Monthly deposits, changes between months, leave liability and the annual tax picture. Figures come from locked pay runs only."
      />
      <ScrollArea type="auto" offsetScrollbars>
        <SegmentedControl
          value={kind}
          onChange={(v) => setKind(v)}
          data={[
            { value: 'tax', label: 'Tax deposit' },
            { value: 'funds', label: 'Retirement funds' },
            { value: 'variance', label: 'Pay variance' },
            { value: 'liability', label: 'Leave liability' },
            { value: 'encashed', label: 'Leave encashed' },
            { value: 'settlements', label: 'Settlements' },
            { value: 'annual', label: 'Annual tax' },
            { value: 'certs', label: 'Certificates' },
          ]}
        />
      </ScrollArea>
      {kind === 'tax' || kind === 'funds' ? <MonthReport key={kind} kind={kind} /> : null}
      {kind === 'variance' ? <VarianceReport /> : null}
      {kind === 'liability' ? <LiabilityReport /> : null}
      {kind === 'encashed' ? <EncashedReport fy={fy} setFy={setFy} fyOptions={fyOptions} /> : null}
      {kind === 'settlements' ? <SettlementsReport /> : null}
      {kind === 'annual' ? <AnnualReport fy={fy} setFy={setFy} fyOptions={fyOptions} /> : null}
      {kind === 'certs' ? <Certificates fy={fy} setFy={setFy} fyOptions={fyOptions} /> : null}
      <Alert variant="light" color="gray" icon={<IconInfoCircle size={18} />}>
        Tax rules (bands, deduction limits, the medical credit and the donation deduction) follow the versions under Tax & SSF rules.
        Confirm them with your accountant before filing.
      </Alert>
    </Stack>
  );
}
