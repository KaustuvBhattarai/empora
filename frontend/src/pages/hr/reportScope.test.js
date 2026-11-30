import { describe, expect, it } from 'vitest';
import { everyoneText, scopeHeader, scopeOf, windowOf } from './reportScope';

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

  it('opens the window on Shrawan 1 of the fiscal year, up to the report date', () => {
    expect(windowOf({}, '2026-11-30')).toEqual({ from: '2026-07-17', to: '2026-11-30' });
    expect(windowOf({ asOf: '2026-06-01' }, '2026-11-30')).toEqual({ from: '2025-07-17', to: '2026-06-01' });
    expect(windowOf({ window: { from: '2026-01-01', to: '2026-02-01' } }, '2026-11-30')).toEqual({ from: '2026-01-01', to: '2026-02-01' });
  });
});
