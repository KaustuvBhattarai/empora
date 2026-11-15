import { useCallback, useEffect, useRef, useState } from 'react';

/**
 * The rendered width of an element in CSS pixels, kept up to date with a ResizeObserver. Charts draw at this width,
 * so their text is the size it says (audit 03 CHT-1) instead of being scaled with the card. Returns `[ref, width]`;
 * width is 0 until the first measurement.
 */
export function useElementWidth() {
  const [width, setWidth] = useState(0);
  const observer = useRef(null);
  const ref = useCallback((node) => {
    observer.current?.disconnect();
    observer.current = null;
    if (!node) return;
    const measure = () => setWidth(Math.round(node.getBoundingClientRect().width));
    measure();
    if (typeof ResizeObserver === 'undefined') return;
    observer.current = new ResizeObserver(() => measure());
    observer.current.observe(node);
  }, []);
  useEffect(() => () => observer.current?.disconnect(), []);
  return [ref, width];
}
