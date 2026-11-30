/**
 * What the one-hour idle sign-out counts (UX-002, UX-014). The server ends a session after an hour in which it saw no
 * request that counted as activity; the app's background refreshes do not count (they send X-Empora-Background).
 * This module keeps the two times the idle warning needs, shared by every open tab through localStorage:
 *
 * - `touchedAt`: the last request the server counted, so the server's idle clock started then;
 * - `inputAt`: the last key press, click, tap or scroll the person made in any tab.
 *
 * When there was input after the last counted request, the app sends one ordinary request (at most every few minutes)
 * so the server's clock follows the person, not the open tab. No React here; components/SessionTimeout.jsx reads it.
 */

const TOUCH_KEY = 'hj-session-touch';
const INPUT_KEY = 'hj-session-input';
/** Written when a tab signs out, so the other tabs follow at once. */
export const SIGNED_OUT_KEY = 'hj-session-ended';

/** The server's idle limit until it tells us otherwise (`/auth/me` → session.idleSeconds). */
export const DEFAULT_IDLE_MS = 60 * 60 * 1000;
/** How long before the idle sign-out the warning appears. */
export const WARN_BEFORE_MS = 2 * 60 * 1000;
/** While someone is working, how often their input is passed to the server at most. */
export const KEEPALIVE_EVERY_MS = 4 * 60 * 1000;
/** Background refreshes pause after this long without input (they no longer keep the session open anyway). */
export const POLL_IDLE_MS = 15 * 60 * 1000;

let touched = Date.now();
let input = Date.now();
let lastInputWrite = 0;

function readShared(key) {
  try {
    return Number(window.localStorage.getItem(key)) || 0;
  } catch {
    return 0;
  }
}

function writeShared(key, value) {
  try {
    window.localStorage.setItem(key, String(value));
  } catch {
    /* storage blocked (private mode, policy): this tab still works on its own times */
  }
}

/** A request the server counted as activity has just been answered. */
export function noteServerTouch(at = Date.now()) {
  touched = at;
  writeShared(TOUCH_KEY, at);
}

/** The person pressed a key, clicked, tapped or scrolled. Shared with the other tabs at most every 10 s. */
export function noteInput(at = Date.now()) {
  input = at;
  if (at - lastInputWrite >= 10_000) {
    lastInputWrite = at;
    writeShared(INPUT_KEY, at);
  }
}

export const touchedAt = () => Math.max(touched, readShared(TOUCH_KEY));
export const inputAt = () => Math.max(input, readShared(INPUT_KEY));

/**
 * What the idle timer should do now (pure; unit-tested). `idleMs` is the server's limit.
 * - 'keepalive': there was input since the last counted request, long enough ago to pass it on;
 * - 'signout': the server's idle limit has passed;
 * - 'warn': the sign-out is less than WARN_BEFORE_MS away (with `leftMs`);
 * - 'ok': nothing to do.
 */
export function idleStep({ now, touchedAt: t, inputAt: i, idleMs = DEFAULT_IDLE_MS }) {
  const idleFor = now - t;
  if (i > t && now - t >= Math.min(KEEPALIVE_EVERY_MS, idleMs - WARN_BEFORE_MS) && idleFor < idleMs) return { action: 'keepalive' };
  if (idleFor >= idleMs) return { action: 'signout' };
  if (idleFor >= idleMs - WARN_BEFORE_MS) return { action: 'warn', leftMs: idleMs - idleFor };
  return { action: 'ok' };
}

/** Should a background refresh run now? Not while the tab is hidden, and not after POLL_IDLE_MS without input. */
export function pollAllowed(now = Date.now()) {
  if (typeof document !== 'undefined' && document.hidden) return false;
  return now - inputAt() < POLL_IDLE_MS;
}

/** Tell the other tabs that this one signed out, and why: 'user' (signed out), 'idle' or 'expired'. */
export function announceSignOut(reason = 'user') {
  writeShared(SIGNED_OUT_KEY, `${Date.now()}:${reason}`);
}

/** "1:45" for the warning's countdown. */
export function countdown(ms) {
  const s = Math.max(0, Math.ceil(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}
