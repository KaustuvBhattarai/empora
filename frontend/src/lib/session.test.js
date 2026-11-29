import { afterEach, describe, expect, it, vi } from 'vitest';
import { countdown, DEFAULT_IDLE_MS, idleStep, KEEPALIVE_EVERY_MS, WARN_BEFORE_MS } from './session';
import { api, BACKGROUND_HEADER, READ_TIMEOUT_MS } from '../api/client';
import { isChunkError, referenceCode } from './clientErrors';
import { loadError } from './errors';

const MIN = 60_000;

describe('the idle sign-out (UX-002)', () => {
  const at = (minutesSinceTouch, minutesSinceInput) => {
    const now = 10 * 60 * MIN;
    return idleStep({ now, touchedAt: now - minutesSinceTouch * MIN, inputAt: now - minutesSinceInput * MIN });
  };

  it('does nothing while the last counted request is recent', () => {
    expect(at(1, 1).action).toBe('ok');
    expect(at(30, 40).action).toBe('ok');
  });

  it('passes recent input on to the server every few minutes, not on every key', () => {
    expect(at(2, 1).action).toBe('ok');
    expect(at(KEEPALIVE_EVERY_MS / MIN, 1).action).toBe('keepalive');
    expect(at(50, 0).action).toBe('keepalive');
  });

  it('warns two minutes before the limit when nobody is at the keyboard', () => {
    const warn = at(DEFAULT_IDLE_MS / MIN - 1, 70);
    expect(warn.action).toBe('warn');
    expect(warn.leftMs).toBe(MIN);
    expect(at((DEFAULT_IDLE_MS - WARN_BEFORE_MS) / MIN - 0.5, 70).action).toBe('ok');
  });

  it('signs out at the limit, even if someone touches the keyboard after it', () => {
    expect(at(60, 61).action).toBe('signout');
    expect(at(61, 0).action).toBe('signout');
  });

  it('follows a shorter limit set by the server', () => {
    const now = 1_000_000;
    expect(idleStep({ now, touchedAt: now - 4 * MIN, inputAt: now - 5 * MIN, idleMs: 5 * MIN }).action).toBe('warn');
    expect(idleStep({ now, touchedAt: now - 3 * MIN, inputAt: now - MIN, idleMs: 5 * MIN }).action).toBe('keepalive');
  });

  it('shows the countdown as minutes and seconds', () => {
    expect(countdown(105_000)).toBe('1:45');
    expect(countdown(0)).toBe('0:00');
    expect(countdown(-5)).toBe('0:00');
  });
});

describe('API reads: background flag and time limit (UX-002, UX-015)', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('marks a background read so the server does not count it as activity', async () => {
    const fetch = vi.fn(async () => new Response('{"ok":true}', { status: 200 }));
    vi.stubGlobal('fetch', fetch);
    await api('GET', '/notifications', undefined, { background: true });
    await api('GET', '/notifications');
    expect(fetch.mock.calls[0][1].headers[BACKGROUND_HEADER]).toBe('1');
    expect(fetch.mock.calls[1][1].headers[BACKGROUND_HEADER]).toBeUndefined();
  });

  it('gives up on a read that takes too long, with a message that says so', async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      'fetch',
      vi.fn(
        (_url, init) =>
          new Promise((_resolve, reject) => {
            init.signal.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')));
          }),
      ),
    );
    const pending = api('GET', '/slow').catch((e) => e);
    await vi.advanceTimersByTimeAsync(READ_TIMEOUT_MS + 1);
    const e = await pending;
    vi.useRealTimers();
    expect(e.timeout).toBe(true);
    expect(loadError(e)).toMatch(/taking longer than usual/);
  });

  it('never abandons a write half way', async () => {
    const fetch = vi.fn(async () => new Response('{}', { status: 200 }));
    vi.stubGlobal('fetch', fetch);
    await api('POST', '/payroll/runs', {});
    expect(fetch.mock.calls[0][1].signal).toBeUndefined();
  });
});

describe('crash reports (UX-001)', () => {
  it('makes short reference codes without look-alike characters', () => {
    const code = referenceCode();
    expect(code).toMatch(/^E-[2-9A-HJ-NP-Z]{6}$/);
  });

  it('recognises a part of the app that is gone after a release', () => {
    expect(isChunkError(new TypeError('Failed to fetch dynamically imported module: /assets/LeavePage-x.js'))).toBe(true);
    expect(isChunkError(new TypeError("Cannot read properties of undefined (reading 'length')"))).toBe(false);
  });
});
