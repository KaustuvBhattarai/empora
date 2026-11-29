import { useReducedMotion } from '@mantine/hooks';
import { useEffect, useRef, useState } from 'react';

const STILL = import.meta.env.MODE === 'test';
const easeOut = (t) => 1 - (1 - t) ** 3;
const whole = (n) => Math.round(n).toLocaleString('en-IN');

/**
 * A number that counts up to its value when it first shows, and glides to a new value when it changes (about 0.8 s,
 * easing out). Screen readers get only the final value: the moving digits are hidden from them and the value is
 * written once more, visually hidden. Still under reduced motion and in tests.
 *
 * `format` turns the number into text: whole numbers with Indian grouping by default; pass one for days with a
 * decimal ((n) => n.toFixed(1)), hours and minutes (minutesToHm) or money. It is called with in-between values while
 * counting, so it must accept any number.
 */
export function CountUp({ value, format = whole, duration = 800 }) {
  const reduced = useReducedMotion(false, { getInitialValueInEffect: false });
  const still = STILL || reduced || typeof requestAnimationFrame !== 'function';
  const target = Number(value) || 0;
  const [shown, setShown] = useState(still ? target : 0);
  const from = useRef(still ? target : 0);

  useEffect(() => {
    if (still) {
      from.current = target;
      setShown(target);
      return undefined;
    }
    const a = from.current;
    const t0 = performance.now();
    let id = 0;
    let last = a;
    const tick = (now) => {
      const t = Math.min(1, (now - t0) / duration);
      last = a + (target - a) * easeOut(t);
      setShown(last);
      if (t < 1) id = requestAnimationFrame(tick);
    };
    id = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(id);
      // A change mid-count glides on from where the digits are, not from the old target.
      from.current = last;
    };
  }, [target, still, duration]);

  if (still) return <>{format(target)}</>;
  return (
    <>
      <span aria-hidden="true">{format(shown)}</span>
      <span className="hj-visually-hidden">{format(target)}</span>
    </>
  );
}
