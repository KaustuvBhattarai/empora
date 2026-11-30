import { describe, expect, it } from 'vitest';
import { LEGACY_KEYS, moveLegacyKeys } from './legacyStorage';

function memory(initial = {}) {
  const m = new Map(Object.entries(initial));
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k),
    dump: () => Object.fromEntries(m),
  };
}

describe('storage from before the rename', () => {
  it('moves each old key to its new name once', () => {
    const local = memory({ 'hajiri.kioskKey': 'k1', 'hajiri.offlinePunches': '[{"at":1}]', other: 'x' });
    const session = memory({ 'hajiri.punchKey': '{"key":"p"}' });
    moveLegacyKeys({ localStorage: local, sessionStorage: session });
    expect(local.dump()).toEqual({ 'empora.kioskKey': 'k1', 'empora.offlinePunches': '[{"at":1}]', other: 'x' });
    expect(session.dump()).toEqual({ 'empora.punchKey': '{"key":"p"}' });
    moveLegacyKeys({ localStorage: local, sessionStorage: session });
    expect(local.dump()).toEqual({ 'empora.kioskKey': 'k1', 'empora.offlinePunches': '[{"at":1}]', other: 'x' });
  });

  it('never overwrites a value already under the new key', () => {
    const local = memory({ 'hajiri.deviceToken': 'old', 'empora.deviceToken': 'new' });
    moveLegacyKeys({ localStorage: local });
    expect(local.dump()).toEqual({ 'hajiri.deviceToken': 'old', 'empora.deviceToken': 'new' });
  });

  it('does not throw when storage is blocked', () => {
    const blocked = {
      getItem: () => {
        throw new Error('SecurityError');
      },
    };
    expect(() => moveLegacyKeys({ localStorage: blocked, sessionStorage: undefined })).not.toThrow();
  });

  it('maps every old key to the same name under empora', () => {
    for (const [, from, to] of LEGACY_KEYS) expect(to).toBe(from.replace(/^hajiri\./, 'empora.'));
  });
});
