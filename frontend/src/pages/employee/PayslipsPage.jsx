import { Select, Stack, Text } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { payroll as payApi } from '../../api';
import { useAuth } from '../../auth/AuthProvider';
import { DataTable } from '../../components/DataTable';
import { StatStrip } from '../../components/Kpi';
import { PageHeader } from '../../components/PageHeader';
import { bsMonthLabel, fmtMoney, safeAdToBs, todayNpt } from '../../lib/format';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { MyCertificates } from '../payroll/compliance/MyCertificates';

const runTypeLabel = (s) => s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, ' ') + ' run';

export default function PayslipsPage() {
  const { user } = useAuth();
  const canOpen = useCanOpen();
  const bs = safeAdToBs(todayNpt());
  const curFy = bs ? (bs.month >= 4 ? bs.year : bs.year - 1) : 2083;
  // The fiscal year is in the URL (`fy`), so a link can open the payslips of a given year.
  const [f, setFilters] = useUrlFilters({ fy: String(curFy), employeeId: '' });
  const employeeId = f.employeeId || user?.employeeId || '';
  const own = employeeId === user?.employeeId;
  const years = [curFy - 2, curFy - 1, curFy].map((y) => ({ value: String(y), label: `FY ${y}/${String(y + 1).slice(-2)}` }));
  const fy = years.some((y) => y.value === f.fy) ? f.fy : String(curFy);
  const fyLabel = years.find((y) => y.value === fy)?.label ?? '';
  const q = useQuery(() => payApi.payslips({ employeeId, fiscalYearStart: Number(fy) }), [employeeId, fy], { enabled: !!employeeId });
  const rows = q.data?.payslips ?? [];
  // Tax deducted opens the tax page, which works out this fiscal year's tax for the person signed in.
  const taxLink = own && fy === String(curFy) && canOpen('/me/payslips/tax') ? '/me/payslips/tax' : null;
  // On a phone the table keeps month and net pay in view; the full breakdown is one tap away on the payslip.
  const narrow = useMediaQuery('(max-width: 36em)');
  const sum = (k) => rows.reduce((a, r) => a + Number(r[k] ?? 0), 0);
  return (
    <Stack gap="lg">
      <PageHeader
        title="Payslips"
        subtitle="Payslips appear here once payroll is published for the month."
        actions={
          <Select
            aria-label="Fiscal year"
            value={fy}
            onChange={(v) => v && setFilters({ fy: v })}
            data={years}
            allowDeselect={false}
            w={150}
          />
        }
      />
      {rows.length ? (
        <StatStrip
          label={`Pay in ${fyLabel}`}
          stats={[
            {
              key: 'net',
              label: 'Net pay this year',
              value: fmtMoney(sum('net'), { decimals: 0 }),
              help: `The net pay of the ${rows.length} ${rows.length === 1 ? 'payslip' : 'payslips'} listed below for ${fyLabel}.`,
            },
            {
              key: 'gross',
              label: 'Gross pay this year',
              value: fmtMoney(sum('gross'), { decimals: 0 }),
              help: `Pay before deductions on the payslips listed below for ${fyLabel}.`,
            },
            {
              key: 'tds',
              label: 'Tax deducted',
              value: fmtMoney(sum('tds'), { decimals: 0 }),
              help: `Income tax (TDS) deducted on the payslips listed below for ${fyLabel}.${
                taxLink ? ' Click to see how this year’s tax is worked out.' : ''
              }`,
              ...(taxLink ? { to: taxLink } : {}),
            },
            {
              key: 'count',
              label: 'Payslips',
              value: rows.length,
              help: `Published payslips for ${fyLabel}, listed below, including any extra runs.`,
            },
          ]}
        />
      ) : null}
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        emptyTitle="No payslips for this fiscal year yet"
        emptyHint="They appear here once payroll is published. Try an earlier fiscal year if you're looking for older ones."
        onRetry={() => void q.reload()}
        rowHref={(r) => `/me/payslips/${r.id}`}
        rowLabel={(r) => `Open the payslip for ${bsMonthLabel(r.bs_year ?? 0, r.bs_month ?? 1)}`}
        columns={[
          {
            key: 'period',
            header: 'Month',
            render: (r) => (
              <div>
                <Text size="sm" fw={500}>
                  {bsMonthLabel(r.bs_year ?? 0, r.bs_month ?? 1)}
                </Text>
                {r.run_type && r.run_type !== 'regular' ? (
                  <Text size="xs" c="dimmed">
                    {runTypeLabel(r.run_type)}
                  </Text>
                ) : null}
              </div>
            ),
          },
          {
            key: 'net',
            header: 'Net pay',
            align: 'right',
            render: (r) => (
              <Text span size="sm" fw={600} className="num">
                {fmtMoney(r.net)}
              </Text>
            ),
          },
          ...(narrow
            ? []
            : [
                {
                  key: 'paid',
                  header: 'Paid days',
                  align: 'right',
                  render: (r) => (
                    <>
                      <span className="num">{Number(r.paid_days)}</span>
                      {Number(r.lop_days) > 0 ? (
                        <Text span size="xs" c="dimmed" className="num">{` (${Number(r.lop_days)} unpaid)`}</Text>
                      ) : null}
                    </>
                  ),
                },
                { key: 'gross', header: 'Gross', align: 'right', render: (r) => <span className="num">{fmtMoney(r.gross)}</span> },
                {
                  key: 'ded',
                  header: 'Deductions',
                  align: 'right',
                  render: (r) => <span className="num">{fmtMoney(r.total_deductions)}</span>,
                },
              ]),
        ]}
      />
      {own ? <MyCertificates fiscalYearStart={Number(fy)} /> : null}
    </Stack>
  );
}
