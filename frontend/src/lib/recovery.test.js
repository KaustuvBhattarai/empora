import { describe, expect, it } from 'vitest';
import { newPasswordProblem, RESET_METHODS, resetError, tokenFromHash, validUntil } from './recovery';

const err = (status, message) => Object.assign(new Error(message), { status });
const TOKEN = 'k3J9_xQ-2mN8pL4vR7tY1wZ5aB6cD0eF8gH2iJ4kL6m';

describe('the token in a reset link', () => {
  it('is read from the fragment, with or without the hash sign', () => {
    expect(tokenFromHash(`#token=${TOKEN}`)).toBe(TOKEN);
    expect(tokenFromHash(`token=${TOKEN}`)).toBe(TOKEN);
  });
  it('is null when missing, cut short or not a token', () => {
    expect(tokenFromHash('')).toBeNull();
    expect(tokenFromHash(undefined)).toBeNull();
    expect(tokenFromHash('#token=short')).toBeNull();
    expect(tokenFromHash('#token=<script>alert(1)</script>xxxxxxxxxxxx')).toBeNull();
    expect(tokenFromHash('#other=value')).toBeNull();
  });
});

describe('a new password before it is sent', () => {
  it('must be typed the same twice and be long enough', () => {
    expect(newPasswordProblem('tea-garden-monsoon', 'tea-garden-monsoom')).toMatch(/do not match/);
    expect(newPasswordProblem('short', 'short')).toMatch(/at least 12/);
    expect(newPasswordProblem('tea-garden-monsoon', 'tea-garden-monsoon')).toBeNull();
  });
});

describe('recovery errors in plain words', () => {
  it('asks for a new link when the link is used, expired or out of date', () => {
    const m = resetError(
      err(400, 'this reset link no longer works: it was used, it expired, or the password changed since. Ask for a new one'),
    );
    expect(m.restart).toBe(true);
    expect(m.message).toMatch(/Ask for a new one/);
  });
  it('keeps the password rules the server gives, without restarting', () => {
    const m = resetError(err(400, 'Password must not contain your name or e-mail address'));
    expect(m.restart).toBeUndefined();
    expect(m.message).toBe('Password must not contain your name or e-mail address.');
  });
  it('explains throttling, a missing feature, the network and the server', () => {
    expect(resetError(err(429, 'too many password reset attempts')).message).toMatch(/Wait 15 minutes/);
    expect(resetError(err(404, 'not available')).message).toMatch(/Ask your HR team/);
    expect(resetError(err(0, 'No connection')).message).toMatch(/cannot be reached/);
    expect(resetError(err(503, 'down')).message).toMatch(/problem on the server/);
    expect(resetError(err(400, '')).message).toBe('That did not work. Try again.');
  });
});

describe('HR reset methods and their expiry', () => {
  it('offers a temporary password and a link, each explained', () => {
    expect(RESET_METHODS.map((m) => m.value)).toEqual(['temporary', 'link']);
    for (const m of RESET_METHODS) expect(m.help.length).toBeGreaterThan(40);
  });
  it('says until when, in Nepal time', () => {
    expect(validUntil('2026-11-17T08:20:00Z')).toBe('14:05 on 1 Mangsir 2083');
    expect(validUntil('not a date')).toBe('');
  });
});
