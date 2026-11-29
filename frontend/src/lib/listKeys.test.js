import { describe, expect, it } from 'vitest';
import { listKeyAction } from './listKeys';

describe('list shortcuts (UX-016)', () => {
  const key = (k, extra = {}) => ({ key: k, ctrlKey: false, metaKey: false, altKey: false, defaultPrevented: false, ...extra });

  it('"/" jumps to the list search unless someone is typing', () => {
    expect(listKeyAction(key('/'))).toBe('focus-search');
    expect(listKeyAction(key('/', { typing: true }))).toBeNull();
  });

  it('ArrowDown in the search moves to the first row', () => {
    expect(listKeyAction(key('ArrowDown', { typing: true, inSearch: true }))).toBe('first-row');
    expect(listKeyAction(key('ArrowDown', { typing: true }))).toBeNull();
  });

  it('leaves keys with Ctrl, Alt or Cmd, handled keys and keys inside a dialog alone', () => {
    expect(listKeyAction(key('/', { ctrlKey: true }))).toBeNull();
    expect(listKeyAction(key('/', { metaKey: true }))).toBeNull();
    expect(listKeyAction(key('/', { altKey: true }))).toBeNull();
    expect(listKeyAction(key('/', { defaultPrevented: true }))).toBeNull();
    expect(listKeyAction(key('/'), { dialogOpen: true })).toBeNull();
  });
});
