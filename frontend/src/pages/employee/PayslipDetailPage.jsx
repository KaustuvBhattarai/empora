import { Accordion, Button, List, Stack, Text } from '@mantine/core';
import { IconPrinter } from '@tabler/icons-react';
import { useParams } from 'react-router-dom';
import { payroll as payApi } from '../../api';
import { useAuth } from '../../auth/AuthProvider';
import { EmptyState } from '../../components/EmptyState';
import { PageHeader } from '../../components/PageHeader';
import { amount } from '../../components/pay/PayParts';
import { fiscalYearOf, groupLines, sumOf, taxSpread } from '../../components/pay/payslip';
import { PayslipSkeleton } from '../../components/pay/PaySkeleton';
import { FactCard, LineCard, NetPayCard } from '../../components/pay/Statement';
import { bsMonthLabel, fmtAd, fmtMoney, safeAdToBs, todayNpt } from '../../lib/format';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';

const BACK = { to: '/me/payslips', label: 'Payslips' };

/**
 * One payslip as a calm statement: the net pay first, then earnings and deductions as two lists with their totals,
 * what the employer pays on top set apart, the tax in plain words and the year so far. Print opens the printable
 * payslip (the server's page, which can also be saved as a PDF).
 */
export default function PayslipDetailPage() {
  const { id = '' } = useParams();
  const { user } = useAuth();
  const canOpen = useCanOpen();
  const q = useQuery(() => payApi.payslip(id), [id]);
  if (q.error)
    return (
      <Stack gap="lg" className="hj-pay-page">
        <PageHeader title="Payslip" back={BACK} />
        <EmptyState
          title="Payslip not available"
          hint={`${q.error} Go back to Payslips and pick another month, or ask HR if this one should be visible.`}
        />
      </Stack>
    );
  if (!q.data)
    return (
      <Stack gap="lg" className="hj-pay-page">
        <PageHeader title="Payslip" back={BACK} />
        <PayslipSkeleton />
      </Stack>
    );

  const { payslip: p, company, lines, tax, payChanges = [] } = q.data;
  // The employer as the payslip prints it: name, address and registration number (AD-26).
  const employerLine = [company?.nameEn, company?.address, company?.registrationNo ? `Registration no. ${company.registrationNo}` : null]
    .filter(Boolean)
    .join(', ');
  const { earnings, deductions, employer, noncash } = groupLines(lines);
  const noteOf = (code) => (p.explain ?? []).find((e) => e.code === code)?.text;
  // The tax page works out this fiscal year's tax for the person signed in, so it explains their payslips of this year.
  const now = safeAdToBs(todayNpt());
  const own = !!user?.employeeId && p.employee_id === user.employeeId;
  const thisYear = !!now && fiscalYearOf(p.bs_year, p.bs_month) === fiscalYearOf(now.year, now.month);
  const taxLink = own && thisYear && canOpen('/me/payslips/tax') ? '/me/payslips/tax' : null;
  const spread = taxSpread(tax, p.tds);
  const spreadNote = !spread
    ? null
    : spread.months > 1
      ? `${amount(spread.due)} of the year’s tax was still due, spread evenly over the ${spread.months} months left in the fiscal year, this one included.`
      : `${amount(spread.due)} of the year’s tax was still due, all of it deducted this month, the last of the fiscal year.`;

  return (
    <Stack gap="lg" className="hj-pay-page">
      <PageHeader
        title={bsMonthLabel(p.bs_year, p.bs_month)}
        subtitle={`${p.name_en} (${p.emp_code})${employerLine ? ` · ${employerLine}` : ''}`}
        back={BACK}
        actions={
          <Button
            variant="default"
            leftSection={<IconPrinter size={16} stroke={1.6} />}
            onClick={() => window.open(`/api/v1/payroll/payslips/${id}/html`, '_blank', 'noopener')}
          >
            Print payslip
          </Button>
        }
      />

      <NetPayCard payslip={p} />

      <div className="hj-pay-pair">
        <LineCard
          id="hj-pay-earnings"
          title="Earnings"
          lines={earnings}
          noteOf={noteOf}
          totalLabel="Gross pay"
          total={p.gross}
          empty="No earnings this month."
        />
        <LineCard
          id="hj-pay-deductions"
          title="Deductions"
          lines={deductions}
          noteOf={noteOf}
          totalLabel="Total deductions"
          total={p.total_deductions}
          empty="No deductions this month."
        />
      </div>

      {employer.length ? (
        <LineCard
          id="hj-pay-employer"
          quiet
          title="Paid by your employer"
          caption="Contributions on top of your salary. Not deducted from your pay."
          lines={employer}
          noteOf={noteOf}
          totalLabel="Total paid on top"
          total={sumOf(employer)}
        />
      ) : null}

      {noncash.length ? (
        <LineCard
          id="hj-pay-noncash"
          quiet
          title="Non-cash benefits"
          caption="Benefits you receive in kind. Taxed with your pay, not paid in cash."
          lines={noncash}
          noteOf={noteOf}
          totalLabel="Total non-cash benefits"
          total={sumOf(noncash)}
        />
      ) : null}

      <div className="hj-pay-pair">
        <FactCard
          id="hj-pay-tax"
          title="Tax"
          rows={[
            { label: 'Income tax this month', value: fmtMoney(p.tds), strong: true },
            { label: 'Taxable income this month', value: fmtMoney(p.taxable) },
            ...(spread
              ? [
                  { label: 'Tax for the year, as estimated this month', value: fmtMoney(spread.annual) },
                  { label: 'Deducted earlier this year', value: fmtMoney(spread.before) },
                ]
              : []),
          ]}
          note={spreadNote}
          more={taxLink ? { to: taxLink, label: 'How this year’s tax is worked out' } : null}
        />
        <FactCard
          id="hj-pay-ytd"
          title="Year to date"
          rows={[
            { label: 'Gross pay', value: fmtMoney(p.ytd?.gross ?? '0') },
            ...(p.ytd?.taxable !== undefined ? [{ label: 'Taxable income', value: fmtMoney(p.ytd.taxable) }] : []),
            ...(p.ytd?.tds !== undefined ? [{ label: 'Tax deducted', value: fmtMoney(p.ytd.tds) }] : []),
            ...(Number(p.ytd?.statutory) > 0 ? [{ label: 'Your SSF and PF contributions', value: fmtMoney(p.ytd.statutory) }] : []),
            ...(p.ytd?.net !== undefined ? [{ label: 'Net pay', value: fmtMoney(p.ytd.net) }] : []),
          ]}
          note={`This fiscal year up to and including ${bsMonthLabel(p.bs_year, p.bs_month)}.`}
        />
      </div>

      {payChanges.length ? (
        <FactCard
          id="hj-pay-changes"
          title="Pay changes this month"
          rows={payChanges.map((c) => ({
            label: `${c.head}, from ${fmtAd(c.effective)}`,
            value: `${c.before == null ? '—' : fmtMoney(c.before)} → ${fmtMoney(c.after)}`,
          }))}
        />
      ) : null}

      {(p.explain ?? []).length ? (
        <Accordion variant="contained" radius="lg">
          <Accordion.Item value="explain">
            <Accordion.Control>
              <Text size="sm" fw={500}>
                How this pay was calculated
              </Text>
            </Accordion.Control>
            <Accordion.Panel>
              <List size="sm" spacing={4}>
                {(p.explain ?? []).map((e, i) => (
                  <List.Item key={i}>{String(e.text ?? e.line ?? JSON.stringify(e))}</List.Item>
                ))}
              </List>
            </Accordion.Panel>
          </Accordion.Item>
        </Accordion>
      ) : null}
      <Text size="sm" c="dimmed">
        Question about this payslip? Contact HR. Every line is backed by a rule or a record they can show you.
      </Text>
    </Stack>
  );
}
