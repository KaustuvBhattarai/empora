/** Typed fetch wrapper: JSON in/out, cookie session, normalised errors, 401 → login, 403 password-change → change page. */
import { noteServerTouch } from '../lib/session';

export class ApiError extends Error {
  constructor(status, message, details, issues, suggestion) {
    super(message);
    this.status = status;
    this.details = details;
    this.issues = issues;
    this.suggestion = suggestion;
  }
}

/** Sent with background refreshes (badges, live boards): the server does not count them as activity (UX-002). */
export const BACKGROUND_HEADER = 'X-Empora-Background';
/** How long a read may take before the page offers to try again (UX-015). Writes have no limit: a slow pay run or
 * import must not be abandoned half way by the browser while the server carries on. */
export const READ_TIMEOUT_MS = 30_000;
export const TIMEOUT_MESSAGE = 'This is taking longer than usual. Check your connection and try again.';

const unauthorizedListeners = new Set();
const passwordListeners = new Set();
/** AuthProvider subscribes to be told when the server says the session is gone. */
export function onUnauthorized(fn) {
  unauthorizedListeners.add(fn);
  return () => unauthorizedListeners.delete(fn);
}
/** Fired when any API call answers 403 "password change required" (account flagged after the session started). */
export function onPasswordChangeRequired(fn) {
  passwordListeners.add(fn);
  return () => passwordListeners.delete(fn);
}

export function qs(params) {
  if (!params) return '';
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : '';
}

export const PASSWORD_CHANGE_MESSAGE = 'password change required';
export const TWO_FACTOR_SETUP_MESSAGE = 'two-step sign-in setup required';
const twoFactorListeners = new Set();
/** Fired when the company requires two-step sign-in for this account and it is not set up yet. */
export function onTwoFactorSetupRequired(fn) {
  twoFactorListeners.add(fn);
  return () => twoFactorListeners.delete(fn);
}

export const ONBOARDING_MESSAGE = 'onboarding_required';
const onboardingListeners = new Set();
/** Fired when the person's self-onboarding is pending: everything but the onboarding steps answers 403 until then. */
export function onOnboardingRequired(fn) {
  onboardingListeners.add(fn);
  return () => onboardingListeners.delete(fn);
}

/** The 401 a signed-in person gets for a wrong current password (password change, turning two-step sign-in off). */
export const WRONG_PASSWORD_MESSAGE = 'current password is incorrect';

/**
 * Does a 401 mean the session is gone? Not on the sign-in calls, and not for a wrong current password: the person is
 * still signed in and should see the message, not be sent to the sign-in page. Pure; unit-tested.
 */
export function sessionEnded(status, path, data) {
  if (status !== 401 || path.startsWith('/auth/login')) return false;
  return !(data && typeof data === 'object' && data.error === WRONG_PASSWORD_MESSAGE);
}

/** Turn an error response body into an ApiError (pure; unit-tested). */
export function normalizeError(status, data) {
  const d = data && typeof data === 'object' ? data : {};
  const msg = d.issues?.length
    ? d.issues.map((i) => `${i.path ? `${i.path}: ` : ''}${i.message}`).join('; ')
    : (d.error ?? (typeof data === 'string' && data.trim() ? data.trim() : `Request failed (${status})`));
  // Some endpoints answer 4xx with a structured body and no `error` key (e.g. CSV import row errors); keep the body.
  const details = d.details !== undefined ? d.details : data;
  return new ApiError(status, msg, details, d.issues, d.suggestion);
}

/**
 * One API call. `opts`:
 * - `headers`: extra request headers;
 * - `raw`: answer the body as text;
 * - `blob`: answer {blob, headers} (a PDF and its response headers); an error answer is still read as JSON;
 * - `background`: a refresh the person did not ask for (it does not keep the session open);
 * - `timeout`: milliseconds before giving up (reads default to READ_TIMEOUT_MS, writes to none; 0 for none);
 * - `signal`: an AbortSignal of the caller's own.
 */
export async function api(method, path, body, opts = {}) {
  const headers = { ...(opts.background ? { [BACKGROUND_HEADER]: '1' } : {}), ...(opts.headers ?? {}) };
  const init = { method, credentials: 'include', headers };
  if (body !== undefined) {
    if (typeof body === 'string' || body instanceof FormData) init.body = body;
    else {
      init.body = JSON.stringify(body);
      init.headers = { 'Content-Type': 'application/json', ...headers };
    }
  }
  const limit = opts.timeout ?? (method === 'GET' ? READ_TIMEOUT_MS : 0);
  const timer = limit > 0 && typeof AbortController !== 'undefined' ? new AbortController() : null;
  const handle = timer ? setTimeout(() => timer.abort(), limit) : null;
  if (timer || opts.signal) init.signal = joinSignals(timer?.signal, opts.signal);
  let res;
  try {
    res = await fetch(`/api/v1${path}`, init);
  } catch (e) {
    if (timer?.signal.aborted) throw timeoutError();
    if (opts.signal?.aborted) throw e;
    throw new ApiError(0, 'No connection. Please check your network and try again.');
  } finally {
    if (handle) clearTimeout(handle);
  }
  // The server counted this request as activity (any answer but "no session"): the idle clock restarted.
  if (!opts.background && res.status !== 401) noteServerTouch();
  if (res.status === 401 && !path.startsWith('/auth/login')) {
    const body = await readJson(res);
    if (!sessionEnded(401, path, body)) throw normalizeError(401, body);
    for (const l of unauthorizedListeners) l();
    throw new ApiError(401, 'Your session has ended. Please sign in again.');
  }
  if (opts.raw) {
    if (!res.ok) throw new ApiError(res.status, await res.text());
    return await res.text();
  }
  if (opts.blob && res.ok) return { blob: await res.blob(), headers: res.headers };
  const text = await res.text();
  let data;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    const err = normalizeError(res.status, data);
    if (res.status === 403 && err.message === PASSWORD_CHANGE_MESSAGE) for (const l of passwordListeners) l();
    if (res.status === 403 && err.message === TWO_FACTOR_SETUP_MESSAGE) for (const l of twoFactorListeners) l();
    if (res.status === 403 && err.message === ONBOARDING_MESSAGE) for (const l of onboardingListeners) l();
    throw err;
  }
  return data;
}

function timeoutError() {
  const e = new ApiError(0, TIMEOUT_MESSAGE);
  e.timeout = true;
  return e;
}

/** One signal that aborts when either does (AbortSignal.any where the browser has it). */
function joinSignals(a, b) {
  if (!a || !b) return a ?? b;
  if (typeof AbortSignal !== 'undefined' && AbortSignal.any) return AbortSignal.any([a, b]);
  const c = new AbortController();
  const stop = () => c.abort();
  a.addEventListener('abort', stop, { once: true });
  b.addEventListener('abort', stop, { once: true });
  return c.signal;
}

/** The body as JSON (text when it is not JSON, null when empty or unreadable); reading it also frees the connection. */
async function readJson(res) {
  try {
    const text = await res.text();
    try {
      return text ? JSON.parse(text) : null;
    } catch {
      return text;
    }
  } catch {
    return null;
  }
}

/** Read an unused body to the end, so the browser completes the request and frees its connection. */
async function drain(res) {
  try {
    await res.text();
  } catch {
    /* the body is not needed */
  }
}

/** `opts` as for api(): `{ background: true }` for a read the person did not ask for (a badge, a live board). */
export const get = (path, params, opts) => api('GET', `${path}${qs(params)}`, undefined, opts);
export const post = (path, body) => api('POST', path, body ?? {});
export const put = (path, body) => api('PUT', path, body ?? {});
export const patch = (path, body) => api('PATCH', path, body ?? {});
export const del = (path, body) => api('DELETE', path, body);

/** Download a CSV/text endpoint through the session and save it with a filename. */
export async function download(path, filename) {
  const res = await fetch(`/api/v1${path}`, { credentials: 'include' });
  if (res.status === 401) {
    await drain(res);
    for (const l of unauthorizedListeners) l();
    throw new ApiError(401, 'Your session has ended. Please sign in again.');
  }
  if (!res.ok) {
    const text = await res.text();
    let data = text;
    try {
      data = JSON.parse(text);
    } catch {
      /* plain text */
    }
    throw normalizeError(res.status, data);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function errorMessage(e) {
  if (e instanceof ApiError) return e.message;
  if (e instanceof Error) return e.message;
  return 'Something went wrong. Please try again.';
}
