import { fmtMoney } from '../lib/format';

/**
 * An amount of money, written once with its currency (audit 03 CPY-2), in tabular figures so columns line up.
 * `value`: a decimal string or number; `decimals`: 2 by default; `period`: optional "a month", "a year".
 */
export function Money({ value, decimals, period, className }) {
  const text = fmtMoney(value, decimals === undefined ? {} : { decimals });
  return (
    <span className={['num', className].filter(Boolean).join(' ')} style={{ whiteSpace: 'nowrap' }}>
      {text}
      {period && text !== '—' ? ` ${period}` : ''}
    </span>
  );
}
