import { Button } from '@mantine/core';
import { IconHome } from '@tabler/icons-react';
import { useEffect, useRef } from 'react';
import { Link } from 'react-router-dom';

/**
 * Nothing waits for a decision: a ring and a check that draw themselves (styles.css .hj-draw; still under reduced
 * motion), one line, and the way home. `home` is where "home" leads, or null where this page is home. `focus` takes
 * the keyboard here when the last request was just decided, so focus is not lost with its card.
 */
export function AllDone({ home, focus = false }) {
  const ref = useRef(null);
  useEffect(() => {
    if (focus) ref.current?.focus();
  }, [focus]);
  return (
    <section ref={ref} className="hj-ap-done" aria-labelledby="hj-ap-done-line" tabIndex={-1}>
      <svg className="hj-ap-done-mark" viewBox="0 0 72 72" width="72" height="72" aria-hidden="true" focusable="false">
        <path className="hj-ap-done-ring hj-draw" pathLength="1" d="M36 3a33 33 0 1 1 0 66a33 33 0 1 1 0-66" />
        <path className="hj-ap-done-check hj-draw" pathLength="1" d="M24 37.5l8.5 8.5L49 28.5" />
      </svg>
      <p id="hj-ap-done-line" className="hj-ap-done-line" role="status">
        <strong>All done.</strong> Nothing is waiting for your decision.
      </p>
      {home ? (
        <Button component={Link} to={home} variant="default" leftSection={<IconHome size={16} stroke={1.7} />}>
          Back to home
        </Button>
      ) : null}
    </section>
  );
}
