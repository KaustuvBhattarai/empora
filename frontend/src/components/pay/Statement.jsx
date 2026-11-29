import { IconChevronRight } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { fmtMoney } from '../../lib/format';
import { MoneyFigure, PayBar, PayStatus } from './PayParts';
import { trimmed } from './payslip';
import './pay.css';

/*
 * One payslip as a calm statement (PayslipDetailPage): the net pay first, then earnings and deductions as two lists
 * with their totals, what the employer pays on top set apart on a quieter ground, and the tax in plain words.
 */

/** The top of a payslip: net pay as the one large figure, its status, earnings against deductions, and the days. */
export function NetPayCard({ payslip: p }) {
  return (
    <section className="hj-pay-hero" aria-labelledby="hj-pay-net">
      <div className="hj-pay-hero-grid">
        <div className="hj-pay-hero-body">
          <h2 id="hj-pay-net" className="hj-pay-label">
            Net pay
          </h2>
          <MoneyFigure value={p.net} />
          <PayStatus payslip={p} />
          {p.held ? (
            <p className="hj-pay-caption" style={{ marginTop: 8 }}>
              {p.held.reason
                ? `Payment on hold: ${p.held.reason}`
                : 'Payment of this payslip is on hold. HR can tell you why and when it is paid.'}
            </p>
          ) : null}
          <PayBar earnings={p.gross} deductions={p.total_deductions} />
        </div>
        <dl className="hj-pay-facts">
          <div>
            <dt>Paid days</dt>
            <dd>{trimmed(p.paid_days)}</dd>
          </div>
          <div>
            <dt>Unpaid days</dt>
            <dd>{trimmed(p.lop_days)}</dd>
          </div>
          <div>
            <dt>Overtime hours</dt>
            <dd>{trimmed(p.ot_hours)}</dd>
          </div>
        </dl>
      </div>
    </section>
  );
}

/**
 * A list of payslip lines with its total: earnings, deductions, or (with `quiet`) what the employer pays on top.
 * `noteOf(code)` gives a line's explanation from the payroll engine, shown under its name.
 */
export function LineCard({ id, title, caption, lines, noteOf, totalLabel, total, empty, quiet }) {
  return (
    <section className="hj-pay-card hj-pay-statement" data-quiet={quiet || undefined} aria-labelledby={id}>
      <div className="hj-pay-card-head">
        <h2 id={id} className="hj-pay-card-title">
          {title}
        </h2>
        {caption ? <p className="hj-pay-caption">{caption}</p> : null}
      </div>
      {lines.length ? (
        <ul className="hj-pay-lines">
          {lines.map((l) => {
            const note = noteOf?.(l.code);
            return (
              <li key={l.code}>
                <span className="hj-pay-line-name">
                  {l.name_en}
                  {note ? <span className="hj-pay-line-note">{String(note)}</span> : null}
                </span>
                <span className="hj-pay-line-amount">{fmtMoney(l.amount, { currency: false })}</span>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="hj-pay-lines-empty">{empty}</p>
      )}
      <div className="hj-pay-total">
        <span>{totalLabel}</span>
        <span className="hj-pay-total-amount">{fmtMoney(total)}</span>
      </div>
    </section>
  );
}

/**
 * A card of labelled amounts: the tax of the payslip, or the year so far. A row with `strong` leads the card; `note`
 * is one plain sentence under the rows and `more` a link onward (`{ to, label }`).
 */
export function FactCard({ id, title, rows, note, more }) {
  return (
    <section className="hj-pay-card hj-pay-sheet" aria-labelledby={id}>
      <div className="hj-pay-card-head">
        <h2 id={id} className="hj-pay-card-title">
          {title}
        </h2>
      </div>
      <ul className="hj-pay-rows">
        {rows.map((r) => (
          <li key={r.label}>
            <div className="hj-pay-fact" data-strong={r.strong || undefined}>
              <span className="hj-pay-fact-label">{r.label}</span>
              <span className="hj-pay-fact-value">{r.value}</span>
            </div>
          </li>
        ))}
      </ul>
      {note ? <p className="hj-pay-note">{note}</p> : null}
      {more ? (
        <Link to={more.to} className="hj-pay-more">
          {more.label}
          <IconChevronRight size={14} stroke={2} aria-hidden />
        </Link>
      ) : null}
    </section>
  );
}
