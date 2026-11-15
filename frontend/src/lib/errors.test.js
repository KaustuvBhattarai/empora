import { describe, expect, it } from 'vitest';
import { fieldErrors, loadError, sentence, signInError } from './errors';

const err = (status, message, extra = {}) => Object.assign(new Error(message), { status, ...extra });

describe('sentence', () => {
  it('capitalises and ends with a full stop', () => {
    expect(sentence('invalid email or password')).toBe('Invalid email or password.');
    expect(sentence('Done!')).toBe('Done!');
    expect(sentence('  ')).toBe('');
    expect(sentence(undefined)).toBe('');
  });
});

describe('signInError', () => {
  it('says the email or password is wrong without saying which', () => {
    expect(signInError(err(401, 'invalid email or password')).message).toBe(
      'The email or password is not right. Check both and try again.',
    );
  });
  it('tells someone whose temporary password expired or was used to ask HR again', () => {
    expect(
      signInError(err(401, 'this temporary password has expired or was already used; ask HR to reset your password again')).message,
    ).toBe('This temporary password has expired or was already used. Ask your HR team to reset your password again.');
  });
  it('explains a lost connection', () => {
    expect(signInError(err(0, 'No connection. Please check your network and try again.')).message).toMatch(/cannot be reached/);
  });
  it("keeps the server's wait time when there were too many attempts", () => {
    expect(signInError(err(429, 'too many failed sign-in attempts; try again in 15 minutes')).message).toBe(
      'Too many failed sign-in attempts; try again in 15 minutes.',
    );
    expect(signInError(err(429, 'Request failed (429)')).message).toMatch(/wait a few minutes/);
  });
  it('explains a locked account, and restarts a two-step sign-in', () => {
    const m = signInError(err(401, 'account temporarily locked; try again later'), 'code');
    expect(m.message).toMatch(/locked for a short while/);
    expect(m.restart).toBe(true);
    expect(signInError(err(401, 'account temporarily locked; try again later')).restart).toBe(false);
  });
  it('starts again from the password when the two-step challenge expired', () => {
    const m = signInError(err(401, 'This sign-in has expired. Enter your password again.'), 'code');
    expect(m.restart).toBe(true);
    expect(m.message).toMatch(/took too long/);
  });
  it('passes a wrong code through as written by the server, without restarting', () => {
    const m = signInError(
      err(401, 'That code is not correct. Use the newest code from your authenticator app, or a recovery code.'),
      'code',
    );
    expect(m.restart).toBeUndefined();
    expect(m.message).toMatch(/^That code is not correct/);
  });
  it('blames the server for a 5xx and never shows an empty message', () => {
    expect(signInError(err(502, 'Bad gateway')).message).toMatch(/problem on the server/);
    expect(signInError({}).message).toBe('You could not be signed in. Try again.');
  });
});

describe('loadError', () => {
  it('says what happened for the usual statuses', () => {
    expect(loadError(err(0, 'x'))).toMatch(/cannot be reached/);
    expect(loadError(err(403, 'forbidden'))).toMatch(/do not have access/);
    expect(loadError(err(404, 'not found'))).toMatch(/could not be found/);
    expect(loadError(err(500, 'boom'))).toMatch(/had a problem/);
  });
  it('makes other messages and plain strings into sentences', () => {
    expect(loadError(err(400, 'month is closed'))).toBe('Month is closed.');
    expect(loadError('list failed')).toBe('List failed.');
    expect(loadError(null)).toBe('This could not be loaded. Try again.');
  });
});

describe('fieldErrors', () => {
  it('keys validation issues by field, first message wins', () => {
    expect(
      fieldErrors({
        issues: [
          { path: ['email'], message: 'invalid email address' },
          { path: ['email'], message: 'second' },
          { path: 'joinDate', message: 'required' },
          { path: [], message: 'ignored' },
        ],
      }),
    ).toEqual({ email: 'Invalid email address.', joinDate: 'Required.' });
    expect(fieldErrors(null)).toEqual({});
  });
});
