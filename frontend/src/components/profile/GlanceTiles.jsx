import { Skeleton } from '@mantine/core';
import { IconChevronRight } from '@tabler/icons-react';
import { useId, useMemo } from 'react';
import { Link } from 'react-router-dom';
import { attendance as attApi } from '../../api';
import { fmtAd } from '../../lib/format';
import { useQuery } from '../../lib/useQuery';
import { CountUp } from '../visual/CountUp';
import { Ring } from '../visual/Ring';
import { attendanceSummary, leaveTaken, monthOf, serviceSpan, tenureParts } from './profileData';
import './profile.css';

const oneDecimal = (n) => n.toFixed(1);
const whole = (n) => String(Math.round(n));

/** A figure with its units small beside it: [{ value, unit, format? }]. */
function Figure({ parts }) {
  return (
    <span className="hj-pf-value">
      {parts.map((p) => (
        <span key={p.unit}>
          <CountUp value={p.value} format={p.format ?? whole} />
          <span className="hj-pf-unit" data-tight={p.unit === '%' || undefined}>
            {p.unit}
          </span>
        </span>
      ))}
    </span>
  );
}

/**
 * One stat tile: a label, a semibold value and a line of context. With `to` it is a link to the records behind the
 * figure, with `onClick` a button; only those rise under the pointer.
 */
function Tile({ label, value, context, aside, to, onClick, loading }) {
  const body = (
    <>
      <span className="hj-pf-tile-label">
        <span>{label}</span>
        {to || onClick ? <IconChevronRight className="hj-pf-tile-go" size={16} stroke={1.8} aria-hidden /> : null}
      </span>
      <span className="hj-pf-tile-row">
        {loading ? <Skeleton height={30} width={96} radius="md" /> : value}
        {aside && !loading ? aside : null}
      </span>
      {context ? <span className="hj-pf-tile-context">{loading ? ' ' : context}</span> : null}
    </>
  );
  if (to)
    return (
      <Link className="hj-pf-tile hj-lift" to={to}>
        {body}
      </Link>
    );
  if (onClick)
    return (
      <button type="button" className="hj-pf-tile hj-lift" onClick={onClick}>
        {body}
      </button>
    );
  return <div className="hj-pf-tile">{body}</div>;
}

/**
 * "At a glance": how long the person has served, their attendance this month (working days before today, by the HR
 * overview's rule), their late arrivals this month (as the attendance page counts them), and the leave they have taken
 * this fiscal year. Each figure comes from a record; where there is none, the tile says so instead of showing a zero.
 *
 * - `balances`: the leave balances query (shared with the rings).
 * - `links`: where the tiles lead, for the person's own page: { attendance, late, leave } as paths, or
 *   `onLeave` for a button (HR's Leave tab).
 */
export function GlanceTiles({ employeeId, employee, balances, today, links = {}, onLeave }) {
  const titleId = useId();
  const month = useMemo(() => monthOf(today), [today]);
  const days = useQuery(() => attApi.days(employeeId, month.startAd, today), [employeeId, month?.startAd, today], {
    enabled: !!employeeId && !!month,
  });
  const span = serviceSpan(employee, today);
  const att = attendanceSummary(days.data?.days, today);
  const taken = leaveTaken(balances?.data?.balances);

  let tenure;
  if (span.phase === 'future') tenure = { value: <span className="hj-pf-value">—</span>, context: `Joins on ${fmtAd(span.joined)}` };
  else if (!span.tenure) tenure = { value: <span className="hj-pf-value">—</span>, context: 'No join date recorded' };
  else
    tenure = {
      value: span.tenure.days === 0 ? <span className="hj-pf-value">First day</span> : <Figure parts={tenureParts(span.tenure)} />,
      context: span.phase === 'left' && span.exit ? `Until ${fmtAd(span.exit)}` : `Since ${fmtAd(span.joined)}`,
    };

  const attLoading = days.loading && !days.data;
  const rate = att.rate;
  const attendance = days.error
    ? { value: <span className="hj-pf-value">—</span>, context: 'Not available' }
    : rate === null
      ? { value: <span className="hj-pf-value">—</span>, context: month ? `No working days yet in ${month.name}` : 'No working days yet' }
      : {
          value: <Figure parts={[{ value: rate, unit: '%' }]} />,
          context: `${att.present} of ${att.working} working ${att.working === 1 ? 'day' : 'days'} in ${month.name}`,
          aside: <Ring size={40} thickness={5} segments={[{ key: 'rate', value: rate, color: 'var(--hj-accent)' }]} total={100} />,
        };
  const late = days.error
    ? { value: <span className="hj-pf-value">—</span>, context: 'Not available' }
    : {
        value: <Figure parts={[{ value: att.late, unit: att.late === 1 ? 'day' : 'days' }]} />,
        context: att.working || att.late ? 'After the shift start and its grace time' : `None yet in ${month?.name ?? 'this month'}`,
      };
  const leaveLoading = balances?.loading && !balances?.data;
  const leave = balances?.error
    ? { value: <span className="hj-pf-value">—</span>, context: 'Not available' }
    : {
        value: <Figure parts={[{ value: taken.days, unit: taken.days === 1 ? 'day' : 'days', format: oneDecimal }]} />,
        context: taken.fiscalYear ? `${taken.fiscalYear} fiscal year` : 'This fiscal year',
      };

  return (
    <section aria-labelledby={titleId}>
      <h2 className="hj-visually-hidden" id={titleId}>
        At a glance
      </h2>
      <ul className="hj-pf-tiles" role="list">
        <li className="hj-pf-rise" style={{ '--hj-pf-i': 1 }}>
          <Tile label="Tenure" {...tenure} />
        </li>
        <li className="hj-pf-rise" style={{ '--hj-pf-i': 2 }}>
          <Tile label="Attendance this month" loading={attLoading} to={links.attendance} {...attendance} />
        </li>
        <li className="hj-pf-rise" style={{ '--hj-pf-i': 3 }}>
          <Tile label="Late arrivals this month" loading={attLoading} to={links.late} {...late} />
        </li>
        <li className="hj-pf-rise" style={{ '--hj-pf-i': 4 }}>
          <Tile label="Leave taken this year" loading={leaveLoading} to={links.leave} onClick={onLeave} {...leave} />
        </li>
      </ul>
    </section>
  );
}
