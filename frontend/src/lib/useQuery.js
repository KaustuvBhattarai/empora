import { useCallback, useEffect, useRef, useState } from 'react';
import { loadError } from './errors';

/**
 * Tiny data hook: runs the fetcher when deps change; ignores stale responses. `error` is the message to show, already
 * in plain words for its status (lib/errors loadError: "You do not have access to this…" for a 403, "This is taking
 * longer than usual…" after the read timeout), so a page that prints it says the same as ErrorState (UX-015).
 * `errorDetail` is the error itself, for a page that needs its status.
 */
export function useQuery(fetcher, deps, opts = {}) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [errorDetail, setErrorDetail] = useState(null);
  const seq = useRef(0);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;
  const enabled = opts.enabled ?? true;

  const run = useCallback(async () => {
    if (!enabled) {
      setLoading(false);
      return;
    }
    const id = ++seq.current;
    setLoading(true);
    setError(null);
    setErrorDetail(null);
    try {
      const d = await fetcherRef.current();
      if (id === seq.current) setData(d);
    } catch (e) {
      if (id === seq.current) {
        setError(loadError(e));
        setErrorDetail(e);
      }
    } finally {
      if (id === seq.current) setLoading(false);
    }
  }, [enabled]);

  useEffect(() => {
    void run();
  }, [run, ...deps]); // eslint-disable-line react-hooks/exhaustive-deps -- the caller's deps decide when to load
  return { data, loading, error, errorDetail, reload: run, setData };
}

/** Wrap an async action with busy state and a toast on failure. */
export function useAction(fn) {
  const [busy, setBusy] = useState(false);
  const wrapped = useCallback(
    async (...args) => {
      setBusy(true);
      try {
        await fn(...args);
      } finally {
        setBusy(false);
      }
    },
    [fn],
  );
  return [wrapped, busy];
}
