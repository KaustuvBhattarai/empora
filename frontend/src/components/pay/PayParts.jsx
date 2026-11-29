import { useReducedMotion } from '@mantine/hooks';
import { useEffect, useState } from 'react';
import { fmtDate, fmtMoney, nptDateOf } from '../../lib/format';
import { StatusPill } from '../StatusBadge';
import { CountUp } from '../visual/CountUp';
import { hasPaisa, moneyParts, payslipStatus, splitShares } from './payslip';
import './pay.css';

/** An amount with its paisa only when it has any: "NPR 77,330", "NPR 77,333.33". */
export const amount = (value) => fmtMoney(value, { decimals: hasPaisa(value) ? 2 : 0 });

function FigureParts({ parts }) {
  return (
    <>
      {parts.sign}
      <span className="hj-pay-cur">{`${parts.currency}\u00a0`}</span>
      {parts.whole}
      {parts.fraction ? <span className="hj-pay-paisa">{parts.fraction}</span> : null}
    </>
  );
}

/**
 * Net pay as the view's one hero figure: the currency small and quiet, the rupees large, the paisa smaller and only
 * when there are any. It counts up when it first shows and glides when the amount changes (CountUp); screen readers
 * get the final amount only.
 */
export function MoneyFigure({ value }) {
  const target = Number(value) || 0;
  // Keep the decimals of the final amount while counting, so paisa do not appear and vanish on the way.
  const decimals = hasPaisa(target) ? 2 : 0;
  const long = moneyParts(target, decimals).whole.replace(/\D/g, '').length >= 8;
  return (
    <span className="hj-figure hj-pay-figure" data-long={long || undefined}>
      <CountUp value={target} format={(n) => <FigureParts parts={moneyParts(n, decimals)} />} />
    </span>
  );
}

/**
 * Earnings against deductions as one thin bar in two parts (accent and a neutral gray: neither is good or bad), with
 * each amount beside it in ink and a small key in its part's colour. The parts grow in when the bar first shows and
 * glide when the amounts change; both stop under reduced motion. The bar itself is hidden from assistive technology
 * because the keys below say the same in words.
 */
export function PayBar({ earnings, deductions }) {
  const reduced = useReducedMotion(false, { getInitialValueInEffect: false });
  const [grown, setGrown] = useState(reduced);
  useEffect(() => {
    if (reduced || typeof requestAnimationFrame !== 'function') {
      setGrown(true);
      return undefined;
    }
    // One frame at zero first, so the parts grow in rather than appear.
    const id = requestAnimationFrame(() => setGrown(true));
    return () => cancelAnimationFrame(id);
  }, [reduced]);
  const shares = splitShares(earnings, deductions);
  if (!shares) return null;
  const parts = [
    { key: 'earn', label: 'Earnings', value: earnings, share: shares.earnings, colour: 'var(--hj-accent)' },
    { key: 'ded', label: 'Deductions', value: deductions, share: shares.deductions, colour: 'var(--hj-line-strong)' },
  ];
  return (
    <div className="hj-pay-split">
      <div className="hj-pay-bar" aria-hidden="true">
        {parts.map((p) =>
          p.share > 0 ? (
            <span
              key={p.key}
              className={`hj-pay-bar-${p.key}`}
              style={{ flexGrow: grown ? p.share : 0 }}
              title={`${p.label} ${amount(p.value)}`}
            />
          ) : null,
        )}
      </div>
      <div className="hj-pay-legend">
        {parts.map((p, i) => (
          <div key={p.key} className="hj-pay-key" data-end={i === 1 || undefined} style={{ '--hj-pay-key': p.colour }}>
            <span className="hj-pay-key-label">{p.label}</span>
            <span className="hj-pay-key-value">{amount(p.value)}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

/**
 * The status of a payslip as a dot and a word, with the day it was published in quiet text: "• Published 3 Mangsir
 * 2083". `children` add facts after it (paid days), each after a small separator. A fact that wraps to a new line
 * leaves its separator behind, out of sight, so no line starts or ends with one.
 */
export function PayStatus({ payslip, children }) {
  const s = payslipStatus(payslip);
  const day = payslip?.published_at ? fmtDate(nptDateOf(payslip.published_at)) : null;
  const extra = (Array.isArray(children) ? children : [children]).filter(Boolean);
  return (
    <div className="hj-pay-meta">
      <div className="hj-pay-meta-in">
        <span className="hj-pay-meta-item">
          <StatusPill tone={s.tone}>{s.label}</StatusPill>
          {day && s.label === 'Published' ? <span>{day}</span> : null}
        </span>
        {extra.map((c, i) => (
          <span key={i} className="hj-pay-meta-item">
            {c}
          </span>
        ))}
      </div>
    </div>
  );
}
