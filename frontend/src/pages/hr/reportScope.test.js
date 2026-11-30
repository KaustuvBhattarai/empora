import { describe, expect, it } from 'vitest';
import { everyoneText, scopeHeader, scopeOf } from './reportScope';

describe('report date and scope', () => {
  it('reads old definitions: includeExited means everyone', () => {
    expect(scopeOf({ includeExited: true })).toBe('everyone');
    expect(scopeOf({ includeExited: false })).toBe('current');
    expect(scopeOf({ scope: 'left', includeExited: true })).toBe('left');
  });

  it('names who and when, in Bikram Sambat', () => {
    expect(scopeHeader({ scope: 'current', asOf: '2026-11-27' }, '2026-11-30')).toBe('Active on 11 Mangsir 2083');
    expect(scopeHeader({ scope: 'left' }, '2026-11-27')).toBe('Retired on 11 Mangsir 2083');
    expect(everyoneText({ scope: 'everyone' })).toBe('every employee, active or left');
  });
});
