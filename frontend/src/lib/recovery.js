/**
 * Password recovery helpers for pages/ForgotPasswordPage, pages/ResetPasswordPage and the reset on pages/hr/UsersPage
 * (docs/security/remediation/account-recovery.md). Pure; unit-tested in recovery.test.js.
 */
import { sentence } from './errors';
import { fmtDate, fmtTime, NPT_OFFSET_MIN } from './format';

/**
 * The reset token in an address's fragment (`#token=...`), or null. The fragment never reaches a server, so the token
 * stays out of access logs and Referer headers; the page sends it in a JSON body.
 */
export function tokenFromHash(hash) {
  const token = new URLSearchParams(String(hash ?? '').replace(/^#/, '')).get('token');
  return token && /^[A-Za-z0-9_-]{20,200}$/.test(token) ? token : null;
}

/** What is wrong with a new password before it is sent (the server checks the rest), or null. */
export function newPasswordProblem(next, again) {
  if (next !== again) return 'The two passwords do not match. Type the same password in both fields.';
  if (next.length < 12) return 'Use at least 12 characters. A short sentence works well.';
  return null;
}

/** Plain words for a failed recovery step. `restart: true` means the link is no good and a new one is needed. */
export function resetError(e) {
  const status = e?.status;
  const msg = String(e?.message ?? '');
  if (status === 0) return { message: 'Empora cannot be reached right now. Check your internet connection and try again.' };
  if (status === 429) return { message: 'Too many attempts from this network. Wait 15 minutes, then try again.' };
  if (/no longer works/i.test(msg))
    return {
      message:
        'This link no longer works. It may have been used already or have expired, or the password was changed since. Ask for a new one.',
      restart: true,
    };
  if (status === 404) return { message: 'Resetting your password by email is not available here. Ask your HR team to reset it for you.' };
  if (status >= 500) return { message: 'Empora had a problem on the server. Try again in a moment.' };
  return { message: sentence(msg) || 'That did not work. Try again.' };
}

/** The two ways HR resets a password (Users & roles). */
export const RESET_METHODS = [
  {
    value: 'temporary',
    label: 'Temporary password',
    help: 'You see a temporary password once, to read out or write down for them. It works for one sign-in within a day, and they choose their own password at that sign-in.',
  },
  {
    value: 'link',
    label: 'Reset link',
    help: 'You get a link once, to send them or open on their phone. It works once, for a day, and lets them choose their own password.',
  },
];

/** "14:05 on 1 Mangsir 2083": when a temporary password or link stops working, in Nepal time. */
export function validUntil(iso) {
  const ms = Date.parse(iso ?? '');
  if (Number.isNaN(ms)) return '';
  const nptDate = new Date(ms + NPT_OFFSET_MIN * 60_000).toISOString().slice(0, 10);
  return `${fmtTime(iso)} on ${fmtDate(nptDate)}`;
}
