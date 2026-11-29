import { useRef } from 'react';
import { axisOf, follow, swipeDecision, threshold } from './swipe';

const SETTLE_MS = 260;

/**
 * Swiping a request card on a touch screen. The card follows a sideways finger (an up-and-down move scrolls as
 * usual: the card is `touch-action: pan-y`), and the card's frame (`.hj-ap-swipe`) shows under it what the swipe asks
 * for: `data-swipe` is "approve" or "reject", and `data-armed` is set once the finger has gone far enough. Lifting the
 * finger there calls `onSwipe(decision)`; the page then asks to confirm, so a swipe never decides by itself. Mouse
 * and pen are left alone, so a pointer never drags a card by accident.
 *
 * The card moves by its style, not by React state, so a swipe costs no render per frame. Returns the handlers to
 * spread on the card.
 */
export function useSwipe(onSwipe, { enabled = true } = {}) {
  const g = useRef(null);
  const swallowClick = useRef(false);
  const onSwipeRef = useRef(onSwipe);
  onSwipeRef.current = onSwipe;

  const frameOf = (el) => el.closest('.hj-ap-swipe');
  const finish = (el, decision) => {
    const frame = frameOf(el);
    el.style.transform = '';
    el.removeAttribute('data-swiping');
    if (frame) {
      frame.removeAttribute('data-armed');
      // The reveal stays while the card glides back over it.
      window.setTimeout(() => {
        if (!el.hasAttribute('data-swiping')) frame.removeAttribute('data-swipe');
      }, SETTLE_MS);
    }
    g.current = null;
    if (decision) onSwipeRef.current?.(decision);
  };

  return {
    onPointerDown(e) {
      if (!enabled || e.pointerType !== 'touch' || !e.isPrimary) return;
      if (e.target.closest('input, textarea, select, [contenteditable="true"]')) return;
      g.current = { id: e.pointerId, x0: e.clientX, y0: e.clientY, axis: null, dx: 0, width: e.currentTarget.offsetWidth, armed: false };
    },
    onPointerMove(e) {
      const s = g.current;
      if (!s || e.pointerId !== s.id) return;
      const el = e.currentTarget;
      const dx = e.clientX - s.x0;
      const dy = e.clientY - s.y0;
      if (!s.axis) {
        s.axis = axisOf(dx, dy);
        if (s.axis === 'y') {
          g.current = null;
          return;
        }
        if (s.axis !== 'x') return;
        el.setPointerCapture?.(e.pointerId);
        el.setAttribute('data-swiping', '');
      }
      s.dx = dx;
      const limit = threshold(s.width);
      el.style.transform = `translate3d(${follow(dx, limit)}px, 0, 0)`;
      const frame = frameOf(el);
      if (!frame) return;
      frame.setAttribute('data-swipe', dx >= 0 ? 'approve' : 'reject');
      const armed = !!swipeDecision(dx, s.width);
      if (armed !== s.armed) {
        s.armed = armed;
        if (armed) {
          frame.setAttribute('data-armed', '');
          // A light tick where the device has one, like a switch passing its point.
          navigator.vibrate?.(8);
        } else frame.removeAttribute('data-armed');
      }
    },
    onPointerUp(e) {
      const s = g.current;
      if (!s || e.pointerId !== s.id) return;
      if (s.axis !== 'x') {
        g.current = null;
        return;
      }
      // The click that ends a swipe is not a press of whatever button the finger started on.
      swallowClick.current = true;
      window.setTimeout(() => {
        swallowClick.current = false;
      }, 400);
      finish(e.currentTarget, swipeDecision(s.dx, s.width));
    },
    onPointerCancel(e) {
      const s = g.current;
      if (!s || e.pointerId !== s.id) return;
      if (s.axis === 'x') finish(e.currentTarget, null);
      else g.current = null;
    },
    onClickCapture(e) {
      if (!swallowClick.current) return;
      swallowClick.current = false;
      e.preventDefault();
      e.stopPropagation();
    },
  };
}
