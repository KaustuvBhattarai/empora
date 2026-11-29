import { IconChevronRight } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { fmtMoney, plural } from '../../lib/format';
import { yearTotals } from './payslip';
import './pay.css';

const rupees = (n) => fmtMoney(n, { decimals: 0 });

/**
 * The fiscal year's totals beside the hero card: net pay, gross pay, tax deducted and how many payslips, over the
 * payslips listed (extra runs included). `taxLink`, when given, makes tax deducted a link to the page that works out
 * this year's tax.
 */
export function PayYear({ rows, fyText, taxLink }) {
  const t = yearTotals(rows);
  return (
    <section className="hj-pay-card hj-pay-year" aria-labelledby="hj-pay-year-title">
      <h2 id="hj-pay-year-title" className="hj-pay-card-title">
        {fyText}
      </h2>
      <span className="hj-pay-label" style={{ marginTop: 16 }}>
        Net pay
      </span>
      {/* Not animated: the hero's net pay is the one figure on the page that counts up. */}
      <span className="hj-pay-year-figure">{rupees(t.net)}</span>
      <ul className="hj-pay-rows">
        <li>
          <div className="hj-pay-fact">
            <span className="hj-pay-fact-label">Gross pay</span>
            <span className="hj-pay-fact-value">{rupees(t.gross)}</span>
          </div>
        </li>
        <li>
          {taxLink ? (
            <Link to={taxLink} className="hj-pay-fact">
              <span className="hj-pay-fact-label">
                Tax deducted
                <IconChevronRight size={14} stroke={2} aria-hidden />
              </span>
              <span className="hj-pay-fact-value">{rupees(t.tds)}</span>
              <span className="hj-visually-hidden">. See how this year’s tax is worked out.</span>
            </Link>
          ) : (
            <div className="hj-pay-fact">
              <span className="hj-pay-fact-label">Tax deducted</span>
              <span className="hj-pay-fact-value">{rupees(t.tds)}</span>
            </div>
          )}
        </li>
        <li>
          <div className="hj-pay-fact">
            <span className="hj-pay-fact-label">Payslips</span>
            <span className="hj-pay-fact-value">{t.count}</span>
          </div>
        </li>
      </ul>
      <p className="hj-pay-caption">{`Totals of the ${plural(t.count, 'payslip')} for ${fyText}, extra runs included.`}</p>
    </section>
  );
}
