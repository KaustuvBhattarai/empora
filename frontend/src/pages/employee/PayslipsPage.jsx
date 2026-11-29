import { Select, Stack } from '@mantine/core';
import { payroll as payApi } from '../../api';
import { useAuth } from '../../auth/AuthProvider';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/feedback';
import { PageHeader } from '../../components/PageHeader';
import { fyLabel } from '../../components/pay/payslip';
import { PayslipHero } from '../../components/pay/PayslipHero';
import { PayslipList } from '../../components/pay/PayslipList';
import { PayslipsSkeleton } from '../../components/pay/PaySkeleton';
import { PayYear } from '../../components/pay/PayYear';
import { safeAdToBs, todayNpt } from '../../lib/format';
import { useCanOpen } from '../../lib/useAccess';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { MyCertificates } from '../payroll/compliance/MyCertificates';

/**
 * My pay, Payslips: the year's payslips as a wallet. The latest payslip is the card at the top (swipe it, or use its
 * buttons or the arrow keys, to move between months), the year's totals sit beside it, and the earlier months are a
 * list below, each opening its payslip.
 */
export default function PayslipsPage() {
  const { user } = useAuth();
  const canOpen = useCanOpen();
  const bs = safeAdToBs(todayNpt());
  const curFy = bs ? (bs.month >= 4 ? bs.year : bs.year - 1) : 2083;
  // The fiscal year is in the URL (`fy`), so a link can open the payslips of a given year. So is the month on the card
  // (`slip`), so coming back from a payslip shows the month that was open.
  const [f, setFilters] = useUrlFilters({ fy: String(curFy), employeeId: '', slip: '' });
  const employeeId = f.employeeId || user?.employeeId || '';
  const own = employeeId === user?.employeeId;
  const years = [curFy - 2, curFy - 1, curFy].map((y) => ({ value: String(y), label: fyLabel(y) }));
  const fy = years.some((y) => y.value === f.fy) ? f.fy : String(curFy);
  const fyText = years.find((y) => y.value === fy)?.label ?? '';
  const q = useQuery(() => payApi.payslips({ employeeId, fiscalYearStart: Number(fy) }), [employeeId, fy], { enabled: !!employeeId });
  const rows = q.data?.payslips ?? [];
  // Tax deducted opens the tax page, which works out this fiscal year's tax for the person signed in.
  const taxLink = own && fy === String(curFy) && canOpen('/me/payslips/tax') ? '/me/payslips/tax' : null;
  const at = Math.max(
    0,
    rows.findIndex((r) => r.id === f.slip),
  );

  let body;
  if (q.error) body = <ErrorState error={q.error} title="The payslips could not be loaded" onRetry={() => void q.reload()} />;
  else if (q.loading) body = <PayslipsSkeleton />;
  else if (!rows.length)
    body = (
      <EmptyState
        title="No payslips for this fiscal year yet"
        hint="They appear here once payroll is published. Try an earlier fiscal year if you're looking for older ones."
      />
    );
  else
    body = (
      <>
        <div className="hj-pay-overview">
          <div className="hj-pay-overview-grid">
            <PayslipHero rows={rows} index={at} onIndex={(i) => setFilters({ slip: i === 0 ? '' : rows[i].id })} />
            <PayYear rows={rows} fyText={fyText} taxLink={taxLink} />
          </div>
        </div>
        {rows.length > 1 ? <PayslipList rows={rows.slice(1)} currentId={rows[at]?.id} title={`Earlier in ${fyText}`} /> : null}
      </>
    );

  return (
    <Stack gap="lg">
      <PageHeader
        title="Payslips"
        subtitle="Payslips appear here once payroll is published for the month."
        actions={
          <Select
            aria-label="Fiscal year"
            value={fy}
            onChange={(v) => v && setFilters({ fy: v, slip: '' })}
            data={years}
            allowDeselect={false}
            w={150}
          />
        }
      />
      {body}
      {own ? <MyCertificates fiscalYearStart={Number(fy)} /> : null}
    </Stack>
  );
}
