/**
 * Report a crash of the interface to the server log (UX-001). The error boundaries call `reportClientError`; it
 * returns the reference code the crash panel shows, so a person can quote it and the team can find the log line.
 * Best effort: a report that cannot be sent is dropped. The same crash on the same page is sent once a minute at most,
 * and one page load sends ten reports at most. Only what the browser knows of the failure is sent, never form contents.
 */

const URL = '/api/v1/client-errors';
const ALPHABET = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ';
const MAX_PER_LOAD = 10;
const recent = new Map();
let sent = 0;

/** A short code such as "E-7KQ2MD": easy to read out, no 0/O or 1/I. */
export function referenceCode(random = Math.random) {
  let s = '';
  for (let i = 0; i < 6; i += 1) s += ALPHABET[Math.floor(random() * ALPHABET.length)];
  return `E-${s}`;
}

/** Did loading a part of the app fail (a release replaced the files)? Then the fix is a reload, not a retry. */
export function isChunkError(error) {
  const text = `${error?.name ?? ''} ${error?.message ?? ''}`;
  return /dynamically imported module|Importing a module script failed|ChunkLoadError|Loading chunk [\w-]+ failed|error loading dynamically/i.test(
    text,
  );
}

export function reportClientError(error, componentStack, kind = 'render') {
  const reference = referenceCode();
  try {
    const path = window.location.pathname;
    const message = String(error?.message ?? error ?? 'unknown error');
    const key = `${path}\u0000${message}`;
    const now = Date.now();
    if (sent >= MAX_PER_LOAD || now - (recent.get(key) ?? 0) < 60_000) return reference;
    recent.set(key, now);
    sent += 1;
    const body = JSON.stringify({
      reference,
      kind,
      message,
      stack: String(error?.stack ?? ''),
      componentStack: String(componentStack ?? ''),
      path,
      build: document.querySelector('script[type="module"][src*="/assets/index-"]')?.getAttribute('src') ?? '',
    });
    void fetch(URL, {
      method: 'POST',
      credentials: 'include',
      keepalive: true,
      headers: { 'Content-Type': 'application/json', 'X-Hajiri-Background': '1' },
      body,
    }).catch(() => undefined);
  } catch {
    /* reporting must never fail the panel */
  }
  return reference;
}
