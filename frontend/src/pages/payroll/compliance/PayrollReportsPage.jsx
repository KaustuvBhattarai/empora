import { Alert, Box, Button, Group, Paper, SegmentedControl, Select, SimpleGrid, Stack, Text, TextInput, ThemeIcon } from '@mantine/core';
import {
  IconArrowLeft,
  IconAdjustments,
  IconArrowRight,
  IconCalendarMinus,
  IconBuildingBank,
  IconCalendarStats,
  IconChartBar,
  IconChartLine,
  IconClockPlus,
  IconFileCertificate,
  IconInfoCircle,
  IconListDetails,
  IconMapPin,
  IconPigMoney,
  IconReceiptTax,
  IconReportAnalytics,
  IconSearch,
  IconSettings,
  IconTable,
  IconTableColumn,
  IconTransfer,
  IconBeach,
  IconCash,
  IconDoorExit,
} from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { leave as leaveApi, payroll as payApi } from '../../../api';
import { compliance } from '../../../api/compliance';
import { DateField } from '../../../components/BsDatePicker';
import { EmployeePicker } from '../../../components/EmployeePicker';
import { EmptyState } from '../../../components/EmptyState';
import { StatStrip } from '../../../components/Kpi';
import { PageHeader } from '../../../components/PageHeader';
import { bsMonthLabel, fmtMoney, safeAdToBs, todayNpt } from '../../../lib/format';
import {
  FILTER_DEFAULTS,
  GROUPS,
  pickFy,
  pickMonth,
  pickRange,
  reportByKey,
  reportQuery,
  runsOf,
  searchReports,
} from '../../../lib/payrollReports';
import { useQuery } from '../../../lib/useQuery';
import { useUrlFilters } from '../../../lib/useUrlFilters';
import { AdjustmentsReport } from './AdjustmentsReport';
import { AttendanceDeductionsReport } from './AttendanceDeductionsReport';
import { ExtraHoursReport } from './ExtraHoursReport';
import { RemoteAreaReport } from './RemoteAreaReport';
import { CustomFundReport } from './CustomFundReport';
import { RetirementStatementReport, TaxSummaryReport } from './AnnualSummaries';
import { PayTrendReport, VarianceRangeReport } from './TrendReports';
import { AbstractReport, ConsolidatedReport, DownloadButton, Failed, PaySummaryReport } from './PayLinesReports';
import { PayrollReportFilters } from './PayrollReportFilters';
import { SalarySheet } from '../SalarySheet';
import { ReportTable } from './ReportTable';
import { SalaryTransferSheet } from './SalaryTransferSheet';
import { CERTIFICATE_FORMATS, LetterSettingsSheet } from './LetterSettings';
import { EmployeeTaxReport } from './EmployeeTaxReport';

const ICON = { size: 16, stroke: 1.6 };
const ICONS = {
  'salary-sheet': IconTable,
  'salary-abstract': IconListDetails,
  'salary-transfer': IconTransfer,
  'adjustment-in-payroll': IconAdjustments,
  'attendance-deduction-amount': IconCalendarMinus,
  'extra-work-hours': IconClockPlus,
  'custom-retirement-fund': IconBuildingBank,
  'pay-summary': IconReportAnalytics,
  'consolidated-salary-sheet': IconTableColumn,
  'annual-tax-summary': IconReceiptTax,
  'retirement-fund-statement': IconPigMoney,
  'tax-deposit': IconReceiptTax,
  'retirement-funds': IconPigMoney,
  'pay-variance': IconChartBar,
  'pay-trend-analysis': IconChartLine,
  'backdated-changes': IconCalendarStats,
  'annual-tax': IconBuildingBank,
  'remote-area-employees': IconMapPin,
  'leave-liability': IconBeach,
  'leave-encashments': IconCash,
  settlements: IconDoorExit,
  'fixed-tax': IconReceiptTax,
  'employee-tax': IconReceiptTax,
  certificates: IconFileCertificate,
};

/** A month report: the shared filters, the table and its download, for every locked run of the processed month. With
 * `tabs`, the report has one sheet per tab (Rigo's TDS and SST sheets, one per fund), each with its own download; people
 * missing a number the sheet needs are named above the table. */
function MonthReport({ name, ctx, note, empty, tabs, tabParam, dash = false, downloadLabel }) {
  const { month, q, file } = ctx;
  const [tab, setTab] = useState(tabs?.[0]?.value ?? null);
  const params = month ? { bsYear: month.year, bsMonth: month.month, ...q, ...(tabs ? { [tabParam]: tab } : {}) } : null;
  const key = JSON.stringify(params);
  const r = useQuery(() => (params ? compliance.report(name, params) : Promise.resolve(null)), [key]);
  const warnings = r.data?.warnings ?? [];
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx} />
        <DownloadButton
          label={downloadLabel}
          disabled={!params || !r.data?.rows?.length}
          onClick={() => compliance.reportCsv(name, params, `${r.data?.filename ?? file}.csv`)}
        />
      </Group>
      {tabs ? <SegmentedControl value={tab} onChange={setTab} data={tabs} aria-label="Sheet" style={{ alignSelf: 'flex-start' }} /> : null}
      {note ? (
        <Text size="sm" c="dimmed">
          {typeof note === 'function' ? note(tab, r.data) : note}
        </Text>
      ) : null}
      {warnings.length ? (
        <Text size="sm" className="hj-note">
          No {warnings[0].missing} on file for {warnings.map((x) => `${x.name} (${x.empCode})`).join(', ')}. Their rows have it blank; add
          it on the employee&rsquo;s profile.
        </Text>
      ) : null}
      {!month ? (
        <EmptyState compact title="No locked pay run yet" />
      ) : r.error ? (
        <Failed error={r.error} />
      ) : (
        <ReportTable result={r.data} empty={empty(month, tab)} dash={dash} />
      )}
    </Stack>
  );
}

/** Pay Variance: Rigo's view over a range (the default), or Empora's view of each person against the previous month. */
function VarianceReport({ ctx }) {
  const [view, setView] = useState('range');
  return (
    <Stack>
      <SegmentedControl
        value={view}
        onChange={setView}
        data={[
          { value: 'range', label: 'Over a range' },
          { value: 'previous', label: 'Against the previous month' },
        ]}
        aria-label="View"
        style={{ alignSelf: 'flex-start' }}
      />
      {view === 'range' ? (
        <VarianceRangeReport ctx={ctx} />
      ) : (
        <PreviousVarianceReport ctx={{ ...ctx, uses: ctx.uses.filter((u) => u !== 'range') }} />
      )}
    </Stack>
  );
}

function PreviousVarianceReport({ ctx }) {
  const runs = useQuery(() => payApi.runs(), []);
  const regular = (runs.data?.runs ?? []).filter((r) => r.run_type === 'regular' && r.computed_at);
  const [runId, setRunId] = useState(null);
  const id = runId ?? regular[0]?.id ?? null;
  const params = id ? { runId: id, ...ctx.q } : null;
  const key = JSON.stringify(params);
  const q = useQuery(() => (params ? compliance.variance(params) : Promise.resolve(null)), [key]);
  const label = (r) =>
    `${r.bs_year && r.bs_month ? bsMonthLabel(r.bs_year, r.bs_month) : r.created_at.slice(0, 10)}${r.locked_at ? '' : ' (not locked)'}`;
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx}>
          <Select
            label="Pay run"
            value={id}
            onChange={setRunId}
            data={regular.map((r) => ({ value: r.id, label: label(r) }))}
            w={200}
            allowDeselect={false}
          />
        </PayrollReportFilters>
        <DownloadButton disabled={!params} onClick={() => compliance.reportCsv('pay-variance', params, 'pay-variance.csv')} />
      </Group>
      <Text size="sm" c="dimmed">
        {q.data?.previous
          ? `Each person's net pay against ${bsMonthLabel(q.data.previous.bsYear, q.data.previous.bsMonth)}, biggest changes first, with the likely reasons.`
          : 'No earlier locked regular run to compare with yet.'}
      </Text>
      {!regular.length ? (
        <EmptyState compact title="No regular pay runs yet" />
      ) : q.error ? (
        <Failed error={q.error} />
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

/** Fixed Tax Employees (Rigo's name): everyone whose income tax is not worked out on the slabs. */
function FixedTaxReport() {
  const q = useQuery(() => compliance.fixedTax(), []);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <Text size="sm" c="dimmed">
          Employees taxed at a fixed flat rate of their monthly taxable pay, or not taxed at all. Set on the employee profile, Income tax.
        </Text>
        <DownloadButton onClick={() => compliance.fixedTaxCsv()} />
      </Group>
      {q.data ? <ReportTable empty="Everyone is taxed on the slabs" result={q.data} /> : null}
    </Stack>
  );
}

/** Encashable leave types, for the report pickers. */
function useLeaveTypes() {
  const q = useQuery(() => leaveApi.types(), []);
  const list = Array.isArray(q.data) ? q.data : (q.data?.types ?? []);
  return list.filter((t) => t.encashable).map((t) => ({ value: t.id, label: t.name_en }));
}

function LiabilityReport({ ctx }) {
  const [asOf, setAsOf] = useState(todayNpt());
  const [leaveTypeId, setLeaveTypeId] = useState(null);
  const types = useLeaveTypes();
  const params = { asOf, ...(leaveTypeId ? { leaveTypeId } : {}), ...ctx.q };
  const key = JSON.stringify(params);
  const q = useQuery(() => compliance.leaveLiability(params), [key]);
  // A department's total shows that department's rows; the total shows everyone (audit 03 §4.2 #25).
  const [dept, setDept] = useState(null);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx}>
          <DateField label="As of" value={asOf} onChange={(v) => v && setAsOf(v)} w={170} />
          <Select
            label="Leave"
            placeholder="All encashable leave"
            clearable
            data={types}
            value={leaveTypeId}
            onChange={setLeaveTypeId}
            w={200}
          />
        </PayrollReportFilters>
        <DownloadButton onClick={() => compliance.reportCsv('leave-liability', params, `leave-liability-${asOf}.csv`)} />
      </Group>
      <Text size="sm" c="dimmed">
        What unused encashable leave would cost: days × basic salary ÷ {q.data?.divisor ?? 'the encashment divisor'} (Payroll settings).
        Year end pays what the leave rules encash then, after carry forward; on exit pays up to the limit on leaving. A dash means the leave
        is not paid out at year end. Overdrawn balances are recovered, so they count against the total.
      </Text>
      {q.error ? <Failed error={q.error} /> : null}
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

const ym = (m) => `${m.year}-${String(m.month).padStart(2, '0')}`;

/** RigoHR's Retirement Settlement Sheet (PR-8): every final settlement locked in a range of pay months. */
function SettlementsReport({ ctx }) {
  const query = ctx.range ? { from: ym(ctx.range.from), to: ym(ctx.range.to), ...ctx.q } : null;
  const key = JSON.stringify(query);
  const q = useQuery(() => (query ? compliance.settlements(query) : Promise.resolve(null)), [key]);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx} />
        <DownloadButton disabled={!query} onClick={() => compliance.settlementsCsv(query)} />
      </Group>
      <Text size="sm" c="dimmed">
        Final settlements of people who left, from locked settlement runs, newest exit first. Leave encashment on exit matches the Leave
        Encashment Details report; a loan the settlement could not recover in full is flagged. Open a row for its payslip. The CSV has full
        account numbers.
      </Text>
      {q.error ? (
        <Failed error={q.error} />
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

/** RigoHR's Leave Encashment Details: what locked settlements paid for leave, per type, in a fiscal year. */
function EncashedReport({ ctx }) {
  const [month, setMonth] = useState(null);
  const [leaveTypeId, setLeaveTypeId] = useState(null);
  const types = useLeaveTypes();
  // Months run Shrawan (4) to Ashadh (3) of the next BS year.
  const pick = month ? Number(month) : null;
  const query =
    ctx.fy == null
      ? null
      : {
          bsYear: pick && pick < 4 ? ctx.fy + 1 : ctx.fy,
          ...(pick ? { bsMonth: pick } : {}),
          ...(leaveTypeId ? { leaveTypeId } : {}),
          ...ctx.q,
        };
  const key = JSON.stringify(query);
  const q = useQuery(() => (query ? compliance.leaveEncashments(query) : Promise.resolve(null)), [key]);
  const monthOptions = BS_MONTHS.map((label, i) => ({ value: String(((i + 3) % 12) + 1), label }));
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx}>
          <Select label="Payment month" placeholder="Whole year" clearable data={monthOptions} value={month} onChange={setMonth} w={170} />
          <Select
            label="Leave"
            placeholder="All encashable leave"
            clearable
            data={types}
            value={leaveTypeId}
            onChange={setLeaveTypeId}
            w={200}
          />
        </PayrollReportFilters>
        <DownloadButton disabled={!query} onClick={() => compliance.leaveEncashmentsCsv(query)} />
      </Group>
      <Text size="sm" c="dimmed">
        Leave paid out by locked final settlements and by locked runs that paid the leave year-end, per leave type. The amounts add up to
        each payslip's leave encashment line.
      </Text>
      {q.error ? <Failed error={q.error} /> : <ReportTable result={q.data} empty="No leave encashed in this period" />}
    </Stack>
  );
}

/** Rigo's Annual Tax Calculation: View (Standard or Additional) and State (Active or Retired, Active first, as at Rigo). */
function AnnualReport({ ctx }) {
  const { fy, q: shared } = ctx;
  const [view, setView] = useState('standard');
  const [state, setState] = useState('active');
  const params = fy ? { fiscalYearStart: fy, view, state, ...shared } : null;
  const key = JSON.stringify(params);
  const q = useQuery(() => (params ? compliance.report('annual-tax', params) : Promise.resolve(null)), [key]);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx}>
          <Select
            label="State"
            data={[
              { value: 'active', label: 'Active' },
              { value: 'retired', label: 'Retired' },
            ]}
            value={state}
            onChange={(v) => v && setState(v)}
            allowDeselect={false}
            w={130}
          />
        </PayrollReportFilters>
        <DownloadButton
          disabled={!params || !q.data?.rows?.length}
          onClick={() => compliance.reportCsv('annual-tax', params, `${q.data?.filename ?? `annual-tax-${fy}`}.csv`)}
        />
      </Group>
      <SegmentedControl
        value={view}
        onChange={setView}
        data={[
          { value: 'standard', label: 'Standard' },
          { value: 'additional', label: 'Additional' },
        ]}
        aria-label="View"
        style={{ alignSelf: 'flex-start' }}
      />
      <Text size="sm" c="dimmed">
        Each person&rsquo;s year as the latest locked payslip projects it: income heads (paid so far plus the recurring amount for the
        months to come), retirement funds and deductions, the tax in each band, and the SST and TDS withheld. Retired lists people who left
        during the year.
        {view === 'additional' ? ' On screen a PAN shows its last 4 digits; the download has it in full.' : ''}
      </Text>
      {!fy ? (
        <EmptyState compact title="No locked payslips yet" />
      ) : q.error ? (
        <Failed error={q.error} />
      ) : (
        <ReportTable
          result={q.data}
          empty={state === 'retired' ? 'Nobody left during this fiscal year' : 'No locked payslips in this fiscal year'}
        />
      )}
    </Stack>
  );
}

function Certificates({ ctx }) {
  const bs = safeAdToBs(todayNpt());
  const curFy = bs ? (bs.month >= 4 ? bs.year : bs.year - 1) : 2083;
  const years = ctx.periods?.fiscalYears?.length ? ctx.periods.fiscalYears.map((y) => y.start) : [curFy];
  const [fy, setFy] = useState(null);
  const year = fy ?? years[0];
  const [emp, setEmp] = useState(null);
  const [purpose, setPurpose] = useState('');
  const [format, setFormat] = useState(null);
  const [letter, setLetter] = useState(false);
  // Start from the company's default format (Letter settings), as employees get it.
  useEffect(() => {
    compliance
      .letterSettings()
      .then((r) => setFormat((f) => f ?? r.defaultFormat))
      .catch(() => setFormat((f) => f ?? 'detail'));
  }, []);
  const open = (kind) =>
    emp &&
    window.open(
      compliance.certificateUrl(emp, kind, year, purpose.trim() || undefined, kind === 'salary' ? (format ?? undefined) : undefined),
      '_blank',
      'noopener',
    );
  return (
    <Paper withBorder p="lg">
      <SimpleGrid cols={{ base: 1, sm: 2, md: 4 }}>
        <EmployeePicker value={emp} onChange={setEmp} status="all" />
        <Select
          label="Financial year"
          value={String(year)}
          onChange={(v) => v && setFy(Number(v))}
          data={years.map((y) => ({ value: String(y), label: `FY ${y}/${String(y + 1).slice(-2)}` }))}
          allowDeselect={false}
        />
        <TextInput
          label="Purpose (salary certificate)"
          value={purpose}
          onChange={(e) => setPurpose(e.currentTarget.value)}
          placeholder="e.g. Bank loan"
          maxLength={120}
        />
        <Select
          label="Format (salary certificate)"
          data={CERTIFICATE_FORMATS}
          value={format}
          onChange={(v) => v && setFormat(v)}
          allowDeselect={false}
        />
      </SimpleGrid>
      <Group mt="md" gap="xs">
        <Button leftSection={<IconFileCertificate {...ICON} />} disabled={!emp} onClick={() => open('tax')}>
          Tax certificate
        </Button>
        <Button variant="default" leftSection={<IconFileCertificate {...ICON} />} disabled={!emp} onClick={() => open('salary')}>
          Salary certificate
        </Button>
        <Button variant="subtle" leftSection={<IconSettings {...ICON} />} onClick={() => setLetter(true)} ml="auto">
          Letter settings
        </Button>
      </Group>
      <Text size="xs" c="dimmed" mt="sm">
        Opens a printable page. Employees can open their own certificates from Payslips. Every certificate HR opens is recorded in the audit
        log.
      </Text>
      <LetterSettingsSheet opened={letter} onClose={() => setLetter(false)} onSaved={(r) => setFormat(r.defaultFormat)} />
    </Paper>
  );
}

/** Rigo's Employee Tax Summary and Employee Annual Tax Details (PR-14): one employee, a month or a fiscal year. */
function EmployeeTax({ ctx }) {
  const bs = safeAdToBs(todayNpt());
  const curFy = bs ? (bs.month >= 4 ? bs.year : bs.year - 1) : 2083;
  const years = ctx.periods?.fiscalYears?.length ? ctx.periods.fiscalYears.map((y) => y.start) : [curFy];
  const [fy, setFy] = useState(null);
  const fyOptions = years.map((y) => ({ value: String(y), label: `FY ${y}/${String(y + 1).slice(-2)}` }));
  return <EmployeeTaxReport fy={fy ?? years[0]} setFy={setFy} fyOptions={fyOptions} />;
}

/** Rigo's Monthly Salary Sheet: every locked run of the month added up, or one run, with the shared filters. */
function SalarySheetReport({ ctx }) {
  const runs = runsOf(ctx.periods, ctx.month);
  const [picked, setPicked] = useState('');
  const runId = runs.some((r) => r.id === picked) ? picked : '';
  const params = ctx.month ? { bsYear: ctx.month.year, bsMonth: ctx.month.month, ...ctx.q, ...(runId ? { runId } : {}) } : null;
  return (
    <Stack>
      <PayrollReportFilters {...ctx}>
        <Select
          label="Pay run"
          data={[
            { value: '', label: 'All runs' },
            ...runs.map((r) => ({ value: r.id, label: RUN_LABEL[r.type] ?? r.type.replace(/_/g, ' ') })),
          ]}
          value={runId}
          onChange={(v) => setPicked(v ?? '')}
          allowDeselect={false}
          disabled={runs.length < 2}
          w={190}
        />
      </PayrollReportFilters>
      {params ? <SalarySheet month={params} /> : <EmptyState compact title="No locked pay run yet" />}
    </Stack>
  );
}

/** Salary Transfer Sheet: a locked run of the processed month (the regular run first), then its sheet. */
function TransferReport({ ctx }) {
  const runs = runsOf(ctx.periods, ctx.month);
  const [picked, setPicked] = useState(null);
  const ordered = [...runs.filter((r) => r.type === 'regular'), ...runs.filter((r) => r.type !== 'regular')];
  const runId = ordered.some((r) => r.id === picked) ? picked : (ordered[0]?.id ?? null);
  return (
    <Stack>
      <PayrollReportFilters {...ctx}>
        <Select
          label="Pay run"
          data={ordered.map((r) => ({ value: r.id, label: RUN_LABEL[r.type] ?? r.type.replace(/_/g, ' ') }))}
          value={runId}
          onChange={(v) => v && setPicked(v)}
          allowDeselect={false}
          disabled={ordered.length < 2}
          w={190}
        />
      </PayrollReportFilters>
      {runId ? (
        <SalaryTransferSheet runId={runId} q={ctx.q} bank={ctx.filters.bank || null} onBank={(v) => ctx.setFilters({ bank: v ?? '' })} />
      ) : (
        <EmptyState compact title="No locked pay run yet" />
      )}
    </Stack>
  );
}

const RUN_LABEL = {
  regular: 'Regular run',
  supplementary: 'Supplementary run',
  arrears: 'Arrears run',
  off_cycle: 'Off-cycle run',
  final_settlement: 'Final settlement',
  bonus: 'Bonus run',
};

const fileOf = (name, m) => `${name}-${m ? `${m.year}-${String(m.month).padStart(2, '0')}` : 'month'}`;

/** The body of each report. */
const BODIES = {
  'salary-sheet': (ctx) => <SalarySheetReport ctx={ctx} />,
  'salary-abstract': (ctx) => <AbstractReport ctx={ctx} />,
  'pay-summary': (ctx) => <PaySummaryReport ctx={ctx} />,
  'consolidated-salary-sheet': (ctx) => <ConsolidatedReport ctx={ctx} />,
  'annual-tax-summary': (ctx) => <TaxSummaryReport ctx={ctx} />,
  'retirement-fund-statement': (ctx) => <RetirementStatementReport ctx={ctx} />,
  'salary-transfer': (ctx) => <TransferReport ctx={ctx} />,
  'adjustment-in-payroll': (ctx) => <AdjustmentsReport ctx={ctx} />,
  'attendance-deduction-amount': (ctx) => <AttendanceDeductionsReport ctx={ctx} />,
  'extra-work-hours': (ctx) => <ExtraHoursReport ctx={ctx} />,
  'remote-area-employees': (ctx) => <RemoteAreaReport ctx={ctx} />,
  'custom-retirement-fund': (ctx) => <CustomFundReport ctx={ctx} />,
  'tax-deposit': (ctx) => (
    <MonthReport
      name="tax-deposit"
      ctx={{ ...ctx, file: fileOf('tax-deposit', ctx.month) }}
      tabs={[
        { value: 'tds', label: 'TDS' },
        { value: 'sst', label: 'SST' },
      ]}
      tabParam="sheet"
      dash
      downloadLabel="Download for e-TDS"
      note={(tab, d) =>
        `${tab === 'sst' ? 'Social security tax (the 1% band)' : 'Income tax'} withheld from every locked run of the month, in the IRD e-TDS layout (TDS Type ${d?.tdsType ?? (tab === 'sst' ? '33' : '20')}). Deposit within 25 days of month end. On screen a PAN shows its last 4 digits; the download has it in full.`
      }
      empty={(m, tab) =>
        tab === 'tds'
          ? `No income tax withheld for ${bsMonthLabel(m.year, m.month)}`
          : `No locked payslips for ${bsMonthLabel(m.year, m.month)}`
      }
    />
  ),
  'retirement-funds': (ctx) => (
    <MonthReport
      name="retirement-deposit"
      ctx={{ ...ctx, file: fileOf('retirement-deposit', ctx.month) }}
      tabs={[
        { value: 'ssf', label: 'Social Security Fund' },
        { value: 'pf', label: 'Provident Fund' },
        { value: 'cit', label: 'Citizen Investment Trust' },
        { value: 'other', label: 'Other Fund' },
      ]}
      tabParam="fund"
      note="Contributions from every locked run of the month, in each fund's upload layout. SSF is due within 25 days of month end. Other Fund lists the pay heads marked as a retirement fund in Payroll setup > Components."
      empty={() => 'No contributions this month'}
    />
  ),
  'backdated-changes': (ctx) => (
    <MonthReport
      name="backdated-changes"
      ctx={{ ...ctx, file: fileOf('backdated-changes', ctx.month) }}
      note="Payroll reports group pay by the branch and department saved with each payslip. These payslips were locked before a transfer or designation change that takes effect on or before the month end was entered, so the record now places the person somewhere else."
      empty={(m) => `No backdated changes for ${bsMonthLabel(m.year, m.month)}`}
    />
  ),
  'pay-variance': (ctx) => <VarianceReport ctx={ctx} />,
  'pay-trend-analysis': (ctx) => <PayTrendReport ctx={ctx} />,
  'leave-liability': (ctx) => <LiabilityReport ctx={ctx} />,
  'leave-encashments': (ctx) => <EncashedReport ctx={ctx} />,
  settlements: (ctx) => <SettlementsReport ctx={ctx} />,
  'annual-tax': (ctx) => <AnnualReport ctx={ctx} />,
  'fixed-tax': () => <FixedTaxReport />,
  'employee-tax': (ctx) => <EmployeeTax ctx={ctx} />,
  certificates: (ctx) => <Certificates ctx={ctx} />,
};

function Catalogue({ q, setQ, open }) {
  const shown = searchReports(q);
  return (
    <Stack gap="md">
      <PageHeader
        title="Payroll reports"
        subtitle="Monthly deposit sheets, analysis and the annual tax picture. Figures come from locked pay runs only."
      />
      <TextInput
        leftSection={<IconSearch {...ICON} />}
        placeholder="Search payroll reports"
        aria-label="Search payroll reports"
        value={q}
        onChange={(e) => setQ(e.currentTarget.value)}
        w={{ base: '100%', sm: 300 }}
      />
      {shown.length === 0 ? (
        <EmptyState title={`No report matches “${q}”`} action={{ label: 'Clear the search', onClick: () => setQ('') }} />
      ) : null}
      {GROUPS.filter((g) => shown.some((r) => r.group === g)).map((g) => (
        <Paper withBorder key={g}>
          <Box px="lg" py="sm" style={{ borderBottom: '1px solid var(--hj-line-soft)' }}>
            <Text fw={600} size="sm">
              {g}
            </Text>
          </Box>
          {shown
            .filter((r) => r.group === g)
            .map((r, i) => {
              const Icon = ICONS[r.key] ?? IconChartBar;
              return (
                <Box key={r.key} px="lg" py="md" style={i > 0 ? { borderTop: '1px solid var(--hj-line-soft)' } : undefined}>
                  <Group justify="space-between" align="flex-start" wrap="wrap" gap="md">
                    <Group align="flex-start" gap="md" wrap="nowrap" style={{ flex: '1 1 420px', minWidth: 0 }}>
                      <ThemeIcon variant="light" color="gray" size={36} radius="md">
                        <Icon size={18} stroke={1.6} />
                      </ThemeIcon>
                      <div style={{ minWidth: 0 }}>
                        <Text fw={500} size="sm">
                          {r.title}
                        </Text>
                        <Text size="sm" c="dimmed">
                          {r.desc}
                        </Text>
                      </div>
                    </Group>
                    <Button variant="subtle" rightSection={<IconArrowRight {...ICON} />} onClick={() => open(r.key)}>
                      Open
                    </Button>
                  </Group>
                </Box>
              );
            })}
        </Paper>
      ))}
      <Alert variant="light" color="gray" icon={<IconInfoCircle size={18} />}>
        Tax rules (bands, deduction limits, the medical credit and the donation deduction) follow the versions under Tax & SSF rules.
        Confirm them with your accountant before filing.
      </Alert>
    </Stack>
  );
}

/** HR: payroll reports as Rigo groups them (Monthly Pay Reports, Analytics and Summary, Annual Pay Reports). Each report
 * has an address (/payroll/reports#annual-tax) and shares the filters in the URL with the others. */
export default function PayrollReportsPage() {
  const loc = useLocation();
  const navigate = useNavigate();
  const report = reportByKey(loc.hash.slice(1));
  const [filters, setFilters] = useUrlFilters({ ...FILTER_DEFAULTS, q: '' });
  const periods = useQuery(() => compliance.periods(), []);
  const options = useQuery(() => compliance.filterOptions(), []);
  const open = (key) => navigate({ pathname: loc.pathname, search: loc.search, hash: key || '' });
  if (!report) return <Catalogue q={filters.q} setQ={(v) => setFilters({ q: v })} open={open} />;
  const ctx = {
    uses: report.uses,
    filters,
    setFilters,
    periods: periods.data,
    options: options.data,
    month: pickMonth(filters.month, periods.data),
    fy: pickFy(filters.fy, periods.data),
    range: pickRange(filters, periods.data),
    q: reportQuery(filters, report.uses),
  };
  return (
    <Stack gap="lg">
      <PageHeader title={report.title} subtitle={report.desc} />
      <Group>
        <Button variant="subtle" color="gray" leftSection={<IconArrowLeft {...ICON} />} onClick={() => open('')}>
          All payroll reports
        </Button>
      </Group>
      {periods.error ? <Failed error={periods.error} /> : null}
      {BODIES[report.key](ctx)}
    </Stack>
  );
}
