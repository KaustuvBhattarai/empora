import { Skeleton, Text } from '@mantine/core';
import { IconBeach } from '@tabler/icons-react';
import { useId } from 'react';
import { EmptyState } from '../EmptyState';
import { CountUp } from '../visual/CountUp';
import { Ring } from '../visual/Ring';
import { ringOf, ringWorthy } from './profileData';
import './profile.css';

const oneDecimal = (n) => n.toFixed(1);
const SIZE = 88;

/** What a balance is read against, in words under its ring. */
function contextOf(b, r) {
  if (r.whole !== null) return `of ${oneDecimal(r.whole)} this year`;
  if (r.perEvent) return 'Per event';
  if (b.paid === false) return 'Unpaid';
  return 'None credited yet';
}

/**
 * A leave balance as a ring, in the manner of an activity ring: the days available as an arc of what was credited
 * this fiscal year. Leave granted per event has nothing to be a fraction of, so its ring is a full, quiet one; a type
 * with nothing available is the bare track. The figure and the name stay in ink; only the arc is in the accent. Days
 * waiting for approval are not available, and are said in words.
 */
function BalanceRing({ b }) {
  const r = ringOf(b);
  const fraction = r.whole !== null;
  return (
    <li className="hj-pf-ring">
      <span className="hj-pf-ring-name">{b.nameEn}</span>
      <Ring
        size={SIZE}
        thickness={8}
        total={fraction ? r.whole : 1}
        track={!fraction && r.available > 0 ? 'var(--hj-selected)' : 'var(--hj-fill)'}
        segments={fraction ? [{ key: 'available', value: r.available, color: 'var(--hj-accent)' }] : []}
      >
        <span>
          <span className="hj-pf-ring-value">
            <CountUp value={r.available} format={oneDecimal} />
          </span>
          <span className="hj-pf-ring-unit">{r.available === 1 ? 'day' : 'days'}</span>
        </span>
      </Ring>
      <span className="hj-pf-ring-of">{contextOf(b, r)}</span>
      {r.pending > 0 ? <span className="hj-pf-ring-of">{`${oneDecimal(r.pending)} waiting for approval`}</span> : null}
    </li>
  );
}

/**
 * The person's leave balances as rings, in a card. `balances` is the balances query; `all` shows every leave type
 * (HR's Leave tab), otherwise paid leave and any leave that was used. `action` sits at the head of the card.
 */
export function LeaveRings({ balances, all = false, title = 'Leave balances', action, className, style }) {
  const titleId = useId();
  const rows = balances?.data?.balances ?? [];
  const shown = all ? rows : ringWorthy(rows);
  const fy = rows.find((b) => b.fiscalYear)?.fiscalYear;
  return (
    <section className={['hj-pf-card', className].filter(Boolean).join(' ')} style={style} aria-labelledby={titleId}>
      <div className="hj-pf-card-head">
        <div>
          <h2 className="hj-pf-card-title" id={titleId}>
            {title}
          </h2>
          <p className="hj-pf-card-sub">{fy ? `Available now, ${fy} fiscal year` : 'Available now'}</p>
        </div>
        {action}
      </div>
      {balances?.error ? (
        <Text size="sm" c="dimmed">
          {balances.error}
        </Text>
      ) : !balances?.data ? (
        <ul className="hj-pf-rings" aria-hidden="true">
          {[0, 1, 2].map((i) => (
            <li key={i} className="hj-pf-ring">
              <Skeleton circle height={SIZE} />
              <Skeleton height={12} width={72} radius="md" mt={12} />
            </li>
          ))}
        </ul>
      ) : shown.length ? (
        <ul className="hj-pf-rings" role="list">
          {shown.map((b) => (
            <BalanceRing key={b.leaveTypeId} b={b} />
          ))}
        </ul>
      ) : (
        <EmptyState
          size="card"
          icon={<IconBeach size={20} stroke={1.6} />}
          title="No leave balances"
          hint="Balances appear once leave types are set up."
        />
      )}
    </section>
  );
}
