import { IconChevronRight } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { bsMonthLabel, fmtMoney } from '../../lib/format';
import { SectionTitle } from '../PageHeader';
import { CategoryBadge } from '../StatusBadge';
import { paidDaysText, runTypeLabel, trimmed } from './payslip';
import './pay.css';

/**
 * The year's other payslips under the hero card, as one calm list: each row is a link to its payslip with the month
 * (and the run, for an extra run), paid days, gross, deductions and net pay. On a narrow card a row keeps the month,
 * its paid days and net pay; the full breakdown is one tap away on the payslip. The row of the month the hero card is
 * showing is marked as current.
 *
 * The column headings are for the eye only: each amount also carries its own name for screen readers, so a row reads
 * as "Ashwin 2083, paid days 31, gross NPR 1,38,500.00, …".
 */
export function PayslipList({ rows, currentId, title }) {
  return (
    <section aria-labelledby="hj-pay-list-title">
      <SectionTitle id="hj-pay-list-title">{title}</SectionTitle>
      <div className="hj-pay-card hj-pay-list">
        <div className="hj-pay-list-head" aria-hidden="true">
          <span>Month</span>
          <span>Paid days</span>
          <span>Gross</span>
          <span>Deductions</span>
          <span>Net pay</span>
          <span />
        </div>
        <ul>
          {rows.map((r) => {
            const month = bsMonthLabel(r.bs_year ?? 0, r.bs_month ?? 1);
            const run = runTypeLabel(r.run_type, r.run_name);
            const unpaid = Number(r.lop_days) > 0;
            return (
              <li key={r.id}>
                <Link to={`/me/payslips/${r.id}`} className="hj-pay-row" aria-current={r.id === currentId ? 'true' : undefined}>
                  <span className="hj-pay-row-month">
                    <span className="hj-pay-row-title">
                      {month}
                      {run ? <CategoryBadge size="sm">{run}</CategoryBadge> : null}
                    </span>
                    <span className="hj-pay-row-sub" data-narrow>
                      {paidDaysText(r.paid_days, r.lop_days)}
                    </span>
                  </span>
                  <span data-col="days">
                    <span className="hj-visually-hidden">, paid days </span>
                    {trimmed(r.paid_days)}
                    {unpaid ? <span className="hj-pay-unpaid">{` (${trimmed(r.lop_days)} unpaid)`}</span> : null}
                  </span>
                  <span data-col="gross">
                    <span className="hj-visually-hidden">, gross </span>
                    {fmtMoney(r.gross)}
                  </span>
                  <span data-col="ded">
                    <span className="hj-visually-hidden">, deductions </span>
                    {fmtMoney(r.total_deductions)}
                  </span>
                  <span data-col="net">
                    <span className="hj-visually-hidden">, net pay </span>
                    {fmtMoney(r.net)}
                  </span>
                  <IconChevronRight className="hj-pay-chevron" size={16} stroke={2} aria-hidden />
                </Link>
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
