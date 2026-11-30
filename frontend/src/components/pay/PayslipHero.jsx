import { useReducedMotion } from '@mantine/hooks';
import { IconArrowRight, IconChevronLeft, IconChevronRight } from '@tabler/icons-react';
import { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { bsMonthLabel } from '../../lib/format';
import { CategoryBadge } from '../StatusBadge';
import { MoneyFigure, PayBar, PayStatus } from './PayParts';
import { followOffset, moneyText, neighbour, paidDaysText, runTypeLabel, swipeStep } from './payslip';
import './pay.css';

const monthOf = (r) => bsMonthLabel(r.bs_year ?? 0, r.bs_month ?? 1);
const runOf = (r) => runTypeLabel(r.run_type, r.run_name);

/**
 * The payslip at the top of My pay, as a card in a wallet: the month in words, the net pay as the one large figure,
 * its status and the day it was published, and earnings against deductions. The whole card opens the payslip.
 *
 * `rows` are the year's payslips, newest first; `index` is the one shown (0, the latest, by default) and `onIndex`
 * moves to another. The months run left to right in time, so the earlier month lies to the left:
 * - the two round buttons in the corner step to the earlier or the later month (they stay focusable at either end
 *   and say so, so keyboard focus is never lost);
 * - the left and right arrow keys do the same while the card or its buttons have focus;
 * - on a touch screen (or with a mouse) the card follows a sideways drag and moves on when let go far enough or with
 *   a flick; past the last month it gives a little and springs back. Vertical scrolling stays the browser's.
 * Under reduced motion nothing slides or follows the finger; the month still changes.
 */
export function PayslipHero({ rows, index, onIndex }) {
  const reduced = useReducedMotion(false, { getInitialValueInEffect: false });
  const count = rows.length;
  const at = Math.min(Math.max(0, index), count - 1);
  const p = rows[at];
  const earlier = neighbour(at, 1, count);
  const later = neighbour(at, -1, count);
  const cardRef = useRef(null);
  const drag = useRef(null);
  const swallowClick = useRef(false);
  const flip = useRef(false);
  const [enter, setEnter] = useState(null);
  const [offset, setOffset] = useState(0);
  const [dragging, setDragging] = useState(false);
  const [dragWidth, setDragWidth] = useState(1);
  const [said, setSaid] = useState('');

  /** One step: +1 to the earlier month, −1 to the later one. False at either end. */
  const go = (step) => {
    const next = neighbour(at, step, count);
    if (next === null) return false;
    // The new month comes in from the side it lies on; alternating names restart the motion on every step.
    flip.current = !flip.current;
    setEnter(`${step > 0 ? 'left' : 'right'}-${flip.current ? 'a' : 'b'}`);
    const r = rows[next];
    setSaid(`${monthOf(r)}${runOf(r) ? `, ${runOf(r)}` : ''}. Net pay ${moneyText(r.net)}.`);
    onIndex(next);
    return true;
  };

  const onKeyDown = (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault();
      go(e.key === 'ArrowLeft' ? 1 : -1);
    }
  };

  const width = () => cardRef.current?.offsetWidth ?? 0;

  const onPointerDown = (e) => {
    if (count < 2 || (e.pointerType === 'mouse' && e.button !== 0)) return;
    if (e.target.closest?.('button')) return;
    drag.current = { id: e.pointerId, x: e.clientX, y: e.clientY, t: e.timeStamp, dx: 0, axis: null };
  };

  const onPointerMove = (e) => {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    // A mouse let go outside the card before a drag began: forget it, so hovering does not drag.
    if (e.pointerType === 'mouse' && e.buttons === 0) {
      drag.current = null;
      return;
    }
    const mx = e.clientX - d.x;
    const my = e.clientY - d.y;
    if (!d.axis) {
      if (Math.hypot(mx, my) < 8) return;
      d.axis = Math.abs(mx) > Math.abs(my) ? 'x' : 'y';
      // A mostly vertical move is a scroll: let it be.
      if (d.axis === 'y') {
        drag.current = null;
        return;
      }
      cardRef.current?.setPointerCapture?.(e.pointerId);
      window.getSelection?.()?.removeAllRanges();
      d.width = width();
      setDragWidth(Math.max(1, d.width));
      setEnter(null);
      setDragging(true);
    }
    d.dx = mx;
    if (!reduced) setOffset(followOffset(mx, { canEarlier: earlier !== null, canLater: later !== null, width: d.width }));
  };

  const finish = (e, cancelled) => {
    const d = drag.current;
    drag.current = null;
    if (!d || d.axis !== 'x') return;
    setDragging(false);
    setOffset(0);
    // A drag that ends over the card is not a click on it.
    swallowClick.current = true;
    setTimeout(() => {
      swallowClick.current = false;
    }, 0);
    if (cancelled) return;
    const step = swipeStep({ dx: d.dx, dt: e.timeStamp - d.t, width: d.width });
    if (step) go(step);
  };

  const onClickCapture = (e) => {
    if (!swallowClick.current) return;
    e.preventDefault();
    e.stopPropagation();
  };

  const run = runOf(p);
  const many = count > 1;
  // The month being dragged away fades a little as it goes, so the next one fading in follows on from it.
  const fade = Math.min(0.45, (Math.abs(offset) / dragWidth) * 0.9).toFixed(3);
  const position = `${count - at} of ${count}`;

  return (
    <section
      ref={cardRef}
      className="hj-pay-hero hj-lift"
      aria-roledescription={many ? 'carousel' : undefined}
      aria-label={many ? 'Payslips, one month at a time' : 'Latest payslip'}
      data-swipe={many || undefined}
      data-dragging={dragging || undefined}
      onKeyDown={many ? onKeyDown : undefined}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={(e) => finish(e, false)}
      onPointerCancel={(e) => finish(e, true)}
      onClickCapture={onClickCapture}
      onDragStart={(e) => e.preventDefault()}
    >
      {many ? (
        <div className="hj-pay-nav">
          <button
            type="button"
            className="hj-pay-nav-btn"
            title="Earlier month"
            aria-label={earlier === null ? 'Earlier month, none in this fiscal year' : `Earlier month, ${monthOf(rows[earlier])}`}
            aria-disabled={earlier === null ? 'true' : undefined}
            onClick={() => go(1)}
          >
            <IconChevronLeft size={18} stroke={2} aria-hidden />
          </button>
          <button
            type="button"
            className="hj-pay-nav-btn"
            title="Later month"
            aria-label={later === null ? 'Later month, this is the latest' : `Later month, ${monthOf(rows[later])}`}
            aria-disabled={later === null ? 'true' : undefined}
            onClick={() => go(-1)}
          >
            <IconChevronRight size={18} stroke={2} aria-hidden />
          </button>
        </div>
      ) : null}

      <div className="hj-pay-viewport">
        <div
          className="hj-pay-slide"
          role={many ? 'group' : undefined}
          aria-roledescription={many ? 'slide' : undefined}
          aria-label={many ? `${monthOf(p)}, ${position}` : undefined}
          data-enter={enter ?? undefined}
          data-dragging={dragging || undefined}
          style={offset ? { transform: `translate3d(${offset}px, 0, 0)`, '--hj-pay-fade': fade } : undefined}
          onAnimationEnd={(e) => {
            if (e.target === e.currentTarget) setEnter(null);
          }}
        >
          <div className="hj-pay-hero-head" data-nav={many || undefined}>
            <div style={{ minWidth: 0 }}>
              <p className="hj-pay-kicker">{at === 0 ? 'Latest payslip' : `Payslip ${position}`}</p>
              <h2 className="hj-pay-month">
                {monthOf(p)}
                {run ? <CategoryBadge size="sm">{run}</CategoryBadge> : null}
              </h2>
            </div>
          </div>
          <div className="hj-pay-figure-block">
            <span className="hj-pay-label">Net pay</span>
            <MoneyFigure value={p.net} />
          </div>
          <PayStatus payslip={p}>{paidDaysText(p.paid_days, p.lop_days)}</PayStatus>
          <PayBar earnings={p.gross} deductions={p.total_deductions} />
        </div>
      </div>

      <div className="hj-pay-hero-foot">
        {many ? (
          <div className="hj-pay-dots" aria-hidden="true">
            {rows.map((r, i) => (
              // Oldest on the left, as the months run.
              <span key={r.id} data-on={count - 1 - i === at || undefined} />
            ))}
          </div>
        ) : (
          <span />
        )}
        <Link to={`/me/payslips/${p.id}`} className="hj-pay-open" draggable={false}>
          View payslip<span className="hj-visually-hidden">{` for ${monthOf(p)}${run ? `, ${run}` : ''}`}</span>
          <IconArrowRight size={16} stroke={2} aria-hidden />
        </Link>
      </div>
      <p className="hj-visually-hidden" aria-live="polite">
        {said}
      </p>
    </section>
  );
}
