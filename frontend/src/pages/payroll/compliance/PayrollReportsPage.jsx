import { Alert, Box, Button, Group, Paper, ScrollArea, Select, SimpleGrid, Stack, Table, Text, TextInput, ThemeIcon } from '@mantine/core';
import {
  IconArrowLeft,
  IconArrowRight,
  IconBuildingBank,
  IconCalendarStats,
  IconChartBar,
  IconDownload,
  IconFileCertificate,
  IconInfoCircle,
  IconPigMoney,
  IconReceiptTax,
  IconSearch,
  IconSettings,
  IconTransfer,
  IconBeach,
} from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { payroll as payApi } from '../../../api';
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
  MONEY_KEYS,
  pickFy,
  pickMonth,
  reportByKey,
  reportQuery,
  searchReports,
} from '../../../lib/payrollReports';
import { toast } from '../../../lib/toast';
import { useQuery } from '../../../lib/useQuery';
import { useUrlFilters } from '../../../lib/useUrlFilters';
import { PayrollReportFilters } from './PayrollReportFilters';
import { CERTIFICATE_FORMATS, LetterSettingsSheet } from './LetterSettings';

const ICON = { size: 16, stroke: 1.6 };
const ICONS = {
  'salary-transfer': IconTransfer,
  'tax-deposit': IconReceiptTax,
  'retirement-funds': IconPigMoney,
  'pay-variance': IconChartBar,
  'backdated-changes': IconCalendarStats,
  'annual-tax': IconBuildingBank,
  'leave-liability': IconBeach,
  'fixed-tax': IconReceiptTax,
  certificates: IconFileCertificate,
};

/** A report table: money columns right-aligned and totalled in a Grand Total row; the first column stays in place
 * while the table scrolls sideways. `dash` shows a zero amount as "–" (Rigo's sheets do). */
export function ReportTable({ result, empty, dash = false }) {
  if (!result) return null;
  if (!result.rows.length) return <EmptyState compact title={empty} />;
  const cols = result.columns.filter((c) => c.key !== 'employeeId');
  const money = (k) => MONEY_KEYS.test(k);
  const sticky = (i) =>
    i === 0 ? { position: 'sticky', left: 0, zIndex: 1, background: 'var(--mantine-color-body)', whiteSpace: 'nowrap' } : {};
  const cell = (c, v) => {
    if (!money(c.key) || v === '' || v === null || v === undefined) return v;
    if (dash && Number(v) === 0) return '–';
    return fmtMoney(v, { currency: false });
  };
  return (
    <Paper withBorder style={{ overflow: 'hidden' }}>
      <ScrollArea type="auto">
        <Table striped miw={Math.min(1400, cols.length * 130)} stickyHeader>
          <Table.Thead>
            <Table.Tr>
              {cols.map((c, i) => (
                <Table.Th key={c.key} style={{ textAlign: money(c.key) ? 'right' : 'left', whiteSpace: 'nowrap', ...sticky(i) }}>
                  {c.header}
                </Table.Th>
              ))}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {result.rows.map((r, n) => (
              <Table.Tr key={n}>
                {cols.map((c, i) => (
                  <Table.Td key={c.key} ta={money(c.key) ? 'right' : 'left'} className={money(c.key) ? 'num' : undefined} style={sticky(i)}>
                    {cell(c, r[c.key])}
                  </Table.Td>
                ))}
              </Table.Tr>
            ))}
          </Table.Tbody>
          <Table.Tfoot>
            <Table.Tr>
              {cols.map((c, i) => (
                <Table.Th key={c.key} ta={money(c.key) ? 'right' : 'left'} className="num" style={sticky(i)}>
                  {i === 0
                    ? `Grand Total (${result.rows.length})`
                    : money(c.key) && c.key !== 'dailyRate' && c.key !== 'percent'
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

function Failed({ error }) {
  return (
    <Alert color="red" variant="light">
      {error}
    </Alert>
  );
}

function DownloadButton({ onClick, label = 'Download', disabled }) {
  return (
    <Button
      variant="default"
      leftSection={<IconDownload {...ICON} />}
      disabled={disabled}
      onClick={() => onClick().catch((e) => toast.err(e))}
    >
      {label}
    </Button>
  );
}

/** A month report: the shared filters, the table and its download, for every locked run of the processed month. */
function MonthReport({ name, ctx, note, empty }) {
  const { month, q, file } = ctx;
  const params = month ? { bsYear: month.year, bsMonth: month.month, ...q } : null;
  const key = JSON.stringify(params);
  const r = useQuery(() => (params ? compliance.report(name, params) : Promise.resolve(null)), [key]);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx} />
        <DownloadButton disabled={!params} onClick={() => compliance.reportCsv(name, params, `${file}.csv`)} />
      </Group>
      {note ? (
        <Text size="sm" c="dimmed">
          {note}
        </Text>
      ) : null}
      {!month ? (
        <EmptyState compact title="No locked pay run yet" />
      ) : r.error ? (
        <Failed error={r.error} />
      ) : (
        <ReportTable result={r.data} empty={empty(month)} />
      )}
    </Stack>
  );
}

function VarianceReport({ ctx }) {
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

function LiabilityReport({ ctx }) {
  const [asOf, setAsOf] = useState(todayNpt());
  const params = { asOf, ...ctx.q };
  const key = JSON.stringify(params);
  const q = useQuery(() => compliance.leaveLiability(params), [key]);
  // A department's total shows that department's rows; the total shows everyone (audit 03 §4.2 #25).
  const [dept, setDept] = useState(null);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx}>
          <DateField label="As of" value={asOf} onChange={(v) => v && setAsOf(v)} w={170} />
        </PayrollReportFilters>
        <DownloadButton onClick={() => compliance.reportCsv('leave-liability', params, `leave-liability-${asOf}.csv`)} />
      </Group>
      <Text size="sm" c="dimmed">
        What unused encashable leave would cost if paid out: balance × basic salary ÷ {q.data?.divisor ?? 'the encashment divisor'} days
        (Payroll settings).
      </Text>
      {q.error ? <Failed error={q.error} /> : null}
      {q.data ? (
        <StatStrip
          stats={[
            {
              key: 't',
              label: 'Total liability',
              value: fmtMoney(q.data.total, { decimals: 0 }),
              help: 'What all encashable leave balances would cost if paid out on this date. Click to show every department.',
              onClick: () => setDept(null),
              active: dept === null,
            },
            ...q.data.byDepartment.slice(0, 3).map((d) => ({
              key: d.department,
              label: d.department,
              value: fmtMoney(d.amount, { decimals: 0 }),
              help: `The liability for ${d.department}. Click to show only its balances.`,
              onClick: () => setDept(dept === d.department ? null : d.department),
              active: dept === d.department,
            })),
          ]}
        />
      ) : null}
      {q.data ? (
        <ReportTable
          empty="No encashable leave balances"
          result={{
            columns: [
              { key: 'empCode', header: 'Code' },
              { key: 'name', header: 'Name' },
              { key: 'department', header: 'Department' },
              { key: 'leaveType', header: 'Leave type' },
              { key: 'balance', header: 'Days' },
              { key: 'dailyRate', header: 'Daily rate' },
              { key: 'amount', header: 'Amount' },
            ],
            rows: dept === null ? q.data.rows : q.data.rows.filter((r) => r.department === dept),
          }}
        />
      ) : null}
    </Stack>
  );
}

function AnnualReport({ ctx }) {
  const { fy, q: shared } = ctx;
  const params = fy ? { fiscalYearStart: fy, ...shared } : null;
  const key = JSON.stringify(params);
  const q = useQuery(() => (params ? compliance.report('annual-tax', params) : Promise.resolve(null)), [key]);
  return (
    <Stack>
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <PayrollReportFilters {...ctx} />
        <DownloadButton disabled={!params} onClick={() => compliance.reportCsv('annual-tax', params, `annual-tax-${fy}.csv`)} />
      </Group>
      <Text size="sm" c="dimmed">
        Remuneration, retirement contributions, tax liability and tax deducted for everyone paid in the year, including opening balances.
        Until Ashadh is paid, the liability is the projection from the latest payslip.
      </Text>
      {!fy ? (
        <EmptyState compact title="No locked payslips yet" />
      ) : q.error ? (
        <Failed error={q.error} />
      ) : (
        <ReportTable result={q.data} empty="No locked payslips in this fiscal year" />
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

const fileOf = (name, m) => `${name}-${m ? `${m.year}-${String(m.month).padStart(2, '0')}` : 'month'}`;

/** The body of each report. */
const BODIES = {
  'tax-deposit': (ctx) => (
    <MonthReport
      name="tax-deposit"
      ctx={{ ...ctx, file: fileOf('tax-deposit', ctx.month) }}
      note="Tax withheld from every locked run of the month, split into social security tax (the 1% band) and income tax. Deposit with the tax office within 25 days of month end. The download includes full PANs."
      empty={(m) => `No locked payslips for ${bsMonthLabel(m.year, m.month)}`}
    />
  ),
  'retirement-funds': (ctx) => (
    <MonthReport
      name="retirement-deposit"
      ctx={{ ...ctx, file: fileOf('retirement-deposit', ctx.month) }}
      note="SSF, provident fund, gratuity and CIT for every locked run of the month, to deposit with each fund (SSF within 25 days of month end)."
      empty={(m) => `No locked payslips for ${bsMonthLabel(m.year, m.month)}`}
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
  'leave-liability': (ctx) => <LiabilityReport ctx={ctx} />,
  'annual-tax': (ctx) => <AnnualReport ctx={ctx} />,
  'fixed-tax': () => <FixedTaxReport />,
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
