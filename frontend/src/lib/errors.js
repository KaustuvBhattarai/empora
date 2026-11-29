/**
 * Plain-language error messages (audit 03 CPY-3, FBK-3). The server's wording is written for developers and may
 * change; these helpers recognise the cases people meet and say what happened and what to do next, falling back to
 * the server's text made into a sentence. Pure; unit-tested in errors.test.js.
 */

/** "invalid email or password" → "Invalid email or password." */
export function sentence(text) {
  const t = String(text ?? '').trim();
  if (!t) return '';
  const s = t.charAt(0).toUpperCase() + t.slice(1);
  return /[.!?]$/.test(s) ? s : `${s}.`;
}

const CONNECTION = 'Hajiri cannot be reached right now. Check your internet connection and try again.';

/**
 * The message for a failed sign-in step (`password` or `code`). `restart: true` means the two-step challenge is no
 * longer valid and the person must enter their password again.
 */
export function signInError(e, step = 'password') {
  const status = e?.status;
  const msg = String(e?.message ?? '');
  if (status === 0) return { message: CONNECTION };
  if (status === 429 || /too many/i.test(msg)) {
    // Keep the server's wait time when it gives one ("try again in 15 minutes").
    if (/try again|minute|second|hour/i.test(msg)) return { message: sentence(msg) };
    return { message: 'Too many attempts. For your safety, wait a few minutes, then try again.' };
  }
  if (/invalid email or password|incorrect (email|password)|wrong password/i.test(msg))
    return { message: 'The email or password is not right. Check both and try again.' };
  if (/invalid employee code, pin or password/i.test(msg))
    return { message: 'The employee code, PIN or password is not right. Check them and try again.' };
  if (/temporary password has expired/i.test(msg))
    return { message: 'This temporary password has expired or was already used. Ask your HR team to reset your password again.' };
  if (/temporarily locked|account (is )?locked/i.test(msg))
    return {
      message: 'This account is locked for a short while after too many failed sign-ins. Try again later, or ask your administrator.',
      restart: step === 'code',
    };
  if (step === 'code' && /expired|start again|sign in again|no longer valid|challenge/i.test(msg))
    return { message: 'This sign-in took too long. Enter your email and password again.', restart: true };
  if (status >= 500) return { message: 'Hajiri could not sign you in because of a problem on the server. Try again in a moment.' };
  return { message: sentence(msg) || 'You could not be signed in. Try again.' };
}

/** The message for a page or list that could not load (ErrorState). Accepts an ApiError, an Error or a string. */
export function loadError(e) {
  if (typeof e === 'string') return sentence(e);
  if (e?.timeout) return 'This is taking longer than usual. Check your connection, then try again.';
  const status = e?.status;
  if (status === 0) return CONNECTION;
  if (status === 401) return 'Your session has ended. Sign in again to continue.';
  if (status === 403) return 'You do not have access to this. If you need it for your work, ask HR or your administrator.';
  if (status === 404) return 'This could not be found. It may have been removed or moved.';
  if (status >= 500) return 'Hajiri had a problem loading this. Try again in a moment.';
  return sentence(e?.message) || 'This could not be loaded. Try again.';
}

/**
 * Field errors from a validation response (`issues: [{ path, message }]`), keyed by field name, for form inputs'
 * `error` props. Messages are made into sentences; the field name is not repeated (the input's label says it).
 */
export function fieldErrors(e) {
  const out = {};
  for (const i of e?.issues ?? []) {
    const key = Array.isArray(i.path) ? i.path.join('.') : String(i.path ?? '');
    if (key && !out[key]) out[key] = sentence(i.message);
  }
  return out;
}
