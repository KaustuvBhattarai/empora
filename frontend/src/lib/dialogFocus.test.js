import { describe, expect, it } from 'vitest';
import { SETTLE_MS, shouldRedirect, USER_MOVE_MS } from './dialogFocus';

describe('first focus in a dialog (UX-003)', () => {
  const base = { now: 1000, openedAt: 1000, lastUserMove: -Infinity, hasAutofocus: false };

  it('moves the opening focus off the close button, also when the library focuses it again', () => {
    expect(shouldRedirect(base)).toBe(true);
    expect(shouldRedirect({ ...base, now: 1000 + SETTLE_MS - 1 })).toBe(true);
  });

  it('leaves the close button when the person tabbed or clicked to it', () => {
    expect(shouldRedirect({ ...base, now: 1200, lastUserMove: 1200 - USER_MOVE_MS + 10 })).toBe(false);
  });

  it('does not take the click that opened the dialog for a move to its close button', () => {
    expect(shouldRedirect({ ...base, lastUserMove: 990 })).toBe(true);
    expect(shouldRedirect({ ...base, now: 1080, lastUserMove: 990 })).toBe(true);
  });

  it('leaves a dialog that names its own first focus, and a close button reached long after opening', () => {
    expect(shouldRedirect({ ...base, hasAutofocus: true })).toBe(false);
    expect(shouldRedirect({ ...base, now: 1000 + SETTLE_MS + 1 })).toBe(false);
  });
});
