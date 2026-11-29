import { useMediaQuery } from '@mantine/hooks';
import { CountUp } from '../visual/CountUp';
import { Ring } from '../visual/Ring';
import './home.css';

const days = (n) => n.toFixed(1);
// A closed ring says only "some left", so it is drawn softly; a share of an entitlement is drawn in the accent.
const QUIET = 'color-mix(in srgb, var(--hj-accent) 42%, var(--hj-fill))';

/**
 * Time off on the employee home: a small ring for each leave type with the balance in its middle and the type's name
 * under it. A ring shows a share only when there is a whole to compare with (`entitlement`, when the API sends one);
 * otherwise a balance above zero is a closed ring and nothing left is the bare track, so no total is made up. The
 * words stay in the ink colours; only the ring is in the accent.
 *
 * `balances`: `[{ code, name_en, balance, entitlement? }]` (GET /dashboard/me, leaveBalances).
 */
export function LeaveRings({ balances }) {
  // Smaller on a phone, so four leave types sit in one row.
  const phone = useMediaQuery('(max-width: 36em)', false, { getInitialValueInEffect: false });
  const size = phone ? 60 : 72;
  return (
    <ul className="hj-home-leave" aria-label="Time off balance">
      {balances.map((b) => {
        const balance = Number(b.balance) || 0;
        const whole = Number(b.entitlement);
        const share = Number.isFinite(whole) && whole > 0;
        return (
          <li key={b.code}>
            <Ring
              size={size}
              thickness={phone ? 5 : 6}
              total={share ? whole : 1}
              segments={
                balance > 0 ? [{ key: 'left', value: share ? Math.min(balance, whole) : 1, color: share ? 'var(--hj-accent)' : QUIET }] : []
              }
            >
              <span className="hj-home-leave-centre">
                <span className="hj-figure hj-home-leave-figure">
                  <CountUp value={balance} format={days} />
                </span>
                <span className="hj-home-leave-unit">{balance === 1 ? 'day' : 'days'}</span>
              </span>
            </Ring>
            <span className="hj-home-leave-name">{b.name_en}</span>
          </li>
        );
      })}
    </ul>
  );
}
