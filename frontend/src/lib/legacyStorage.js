/**
 * Browser storage the app wrote under its name before the rename to Empora: a kiosk's key, this device's registration,
 * punches queued while offline and a punch in flight. Each moves once to its current key, so a device keeps them
 * across the update. A value already under the current key is never overwritten (the old one is then left alone).
 */
export const LEGACY_KEYS = [
  ['localStorage', 'hajiri.kioskKey', 'empora.kioskKey'],
  ['localStorage', 'hajiri.deviceToken', 'empora.deviceToken'],
  ['localStorage', 'hajiri.offlinePunches', 'empora.offlinePunches'],
  ['sessionStorage', 'hajiri.punchKey', 'empora.punchKey'],
];

/** Move what is stored under the old keys. Never throws: a browser that blocks storage simply has nothing to move. */
export function moveLegacyKeys(scope = globalThis) {
  for (const [area, from, to] of LEGACY_KEYS) {
    try {
      const store = scope[area];
      const value = store?.getItem(from);
      if (value == null || store.getItem(to) != null) continue;
      store.setItem(to, value);
      store.removeItem(from);
    } catch {
      // Storage refused (private window, blocked site data): nothing to move.
    }
  }
}
