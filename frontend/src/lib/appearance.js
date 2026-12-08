import { ACCENTS, DEFAULT_ACCENT } from '../theme';

/**
 * How the app looks for this person on this device: the dark style (soft dark or pitch black), the accent colour and
 * the wallpaper behind the glass. Kept in this browser only (localStorage, and IndexedDB for a picture of their own):
 * nothing here is sent to the server. The colour scheme itself (light, dark, match the device) is Mantine's setting.
 */
const KEY = 'hj-appearance';
const DB = 'empora-appearance';
/** The database's name before the rename to Empora; a picture saved there moves to DB the first time it is read. */
const LEGACY_DB = 'hajiri-appearance';
const STORE = 'files';
const PICTURE = 'wallpaper';

/** Largest picture kept, on its long edge; larger ones are scaled down before saving. */
export const PICTURE_MAX_EDGE = 2560;
/** Largest file a person may choose (before scaling). */
export const PICTURE_MAX_BYTES = 20 * 1024 * 1024;
export const PICTURE_TYPES = ['image/jpeg', 'image/png', 'image/webp', 'image/avif'];

/**
 * The built-in wallpapers: soft washes of light, drawn by the browser (no image files). Each has a light and a dark
 * form. They are named for skies and places of Nepal, where Empora is used.
 */
export const WALLPAPERS = [
  {
    id: 'sky',
    label: 'Clear sky',
    light:
      'radial-gradient(90rem 44rem at 12% -12%, #B8DCFF 0%, rgba(184, 220, 255, 0) 62%), radial-gradient(60rem 36rem at 96% -6%, #DAD6FF 0%, rgba(218, 214, 255, 0) 58%), radial-gradient(70rem 40rem at 78% 112%, #FFE7CF 0%, rgba(255, 231, 207, 0) 60%), linear-gradient(180deg, #E4EEFA 0%, #EFF2F8 100%)',
    dark: 'radial-gradient(90rem 44rem at 12% -12%, #16324F 0%, rgba(22, 50, 79, 0) 62%), radial-gradient(60rem 36rem at 96% -6%, #2A2552 0%, rgba(42, 37, 82, 0) 58%), radial-gradient(70rem 40rem at 78% 112%, #3A2618 0%, rgba(58, 38, 24, 0) 60%), linear-gradient(180deg, #0B1017 0%, #101014 100%)',
  },
  {
    id: 'dawn',
    label: 'Dawn over Annapurna',
    light:
      'radial-gradient(80rem 40rem at 0% 0%, #D9CCFF 0%, rgba(217, 204, 255, 0) 60%), radial-gradient(70rem 44rem at 100% 8%, #FFD3E0 0%, rgba(255, 211, 224, 0) 58%), radial-gradient(80rem 40rem at 60% 115%, #FFE9B8 0%, rgba(255, 233, 184, 0) 62%), linear-gradient(160deg, #EDE7FB 0%, #FBEFEA 100%)',
    dark: 'radial-gradient(80rem 40rem at 0% 0%, #2B2158 0%, rgba(43, 33, 88, 0) 60%), radial-gradient(70rem 44rem at 100% 8%, #4A1F33 0%, rgba(74, 31, 51, 0) 58%), radial-gradient(80rem 40rem at 60% 115%, #40300F 0%, rgba(64, 48, 15, 0) 62%), linear-gradient(160deg, #110E1C 0%, #15100F 100%)',
  },
  {
    id: 'dusk',
    label: 'Dusk',
    light:
      'radial-gradient(80rem 44rem at 88% -10%, #C5C8FF 0%, rgba(197, 200, 255, 0) 60%), radial-gradient(70rem 40rem at 4% 20%, #E7C9F7 0%, rgba(231, 201, 247, 0) 58%), radial-gradient(80rem 36rem at 40% 118%, #FFCFC2 0%, rgba(255, 207, 194, 0) 60%), linear-gradient(200deg, #E6E7FA 0%, #F5EAF2 100%)',
    dark: 'radial-gradient(80rem 44rem at 88% -10%, #23286B 0%, rgba(35, 40, 107, 0) 60%), radial-gradient(70rem 40rem at 4% 20%, #3F1D55 0%, rgba(63, 29, 85, 0) 58%), radial-gradient(80rem 36rem at 40% 118%, #4B2118 0%, rgba(75, 33, 24, 0) 60%), linear-gradient(200deg, #0D0E1C 0%, #150F16 100%)',
  },
  {
    id: 'phewa',
    label: 'Phewa lake',
    light:
      'radial-gradient(80rem 44rem at 8% 108%, #B5E6F2 0%, rgba(181, 230, 242, 0) 60%), radial-gradient(70rem 40rem at 92% 0%, #BFD4FF 0%, rgba(191, 212, 255, 0) 58%), radial-gradient(60rem 30rem at 40% -10%, #E3F0FF 0%, rgba(227, 240, 255, 0) 60%), linear-gradient(180deg, #E3EDF7 0%, #E6F2F4 100%)',
    dark: 'radial-gradient(80rem 44rem at 8% 108%, #0E3A46 0%, rgba(14, 58, 70, 0) 60%), radial-gradient(70rem 40rem at 92% 0%, #182C5C 0%, rgba(24, 44, 92, 0) 58%), radial-gradient(60rem 30rem at 40% -10%, #14283D 0%, rgba(20, 40, 61, 0) 60%), linear-gradient(180deg, #0A0F15 0%, #0B1214 100%)',
  },
  {
    id: 'rhododendron',
    label: 'Rhododendron',
    light:
      'radial-gradient(80rem 44rem at 96% 104%, #FFC4D2 0%, rgba(255, 196, 210, 0) 60%), radial-gradient(70rem 40rem at 0% -6%, #FFDCD0 0%, rgba(255, 220, 208, 0) 58%), radial-gradient(60rem 36rem at 70% -12%, #EBD2FF 0%, rgba(235, 210, 255, 0) 60%), linear-gradient(170deg, #FBECEC 0%, #F8EAF1 100%)',
    dark: 'radial-gradient(80rem 44rem at 96% 104%, #561729 0%, rgba(86, 23, 41, 0) 60%), radial-gradient(70rem 40rem at 0% -6%, #4A2317 0%, rgba(74, 35, 23, 0) 58%), radial-gradient(60rem 36rem at 70% -12%, #35204F 0%, rgba(53, 32, 79, 0) 60%), linear-gradient(170deg, #170E10 0%, #160E13 100%)',
  },
  {
    id: 'mustang',
    label: 'Mustang',
    light:
      'radial-gradient(80rem 44rem at 10% 110%, #F6D9B0 0%, rgba(246, 217, 176, 0) 60%), radial-gradient(70rem 40rem at 90% -8%, #BDDCFF 0%, rgba(189, 220, 255, 0) 58%), radial-gradient(60rem 36rem at 100% 100%, #F3C9B2 0%, rgba(243, 201, 178, 0) 60%), linear-gradient(180deg, #E9F0F8 0%, #F6EEE4 100%)',
    dark: 'radial-gradient(80rem 44rem at 10% 110%, #4A3414 0%, rgba(74, 52, 20, 0) 60%), radial-gradient(70rem 40rem at 90% -8%, #15304F 0%, rgba(21, 48, 79, 0) 58%), radial-gradient(60rem 36rem at 100% 100%, #45241A 0%, rgba(69, 36, 26, 0) 60%), linear-gradient(180deg, #0B1017 0%, #14110D 100%)',
  },
  {
    id: 'graphite',
    label: 'Graphite',
    light:
      'radial-gradient(80rem 44rem at 0% 0%, #DCDCE2 0%, rgba(220, 220, 226, 0) 60%), radial-gradient(70rem 40rem at 100% 100%, #D2D2DA 0%, rgba(210, 210, 218, 0) 58%), linear-gradient(180deg, #E8E8ED 0%, #EDEDF1 100%)',
    dark: 'radial-gradient(80rem 44rem at 0% 0%, #2A2A2E 0%, rgba(42, 42, 46, 0) 60%), radial-gradient(70rem 40rem at 100% 100%, #222226 0%, rgba(34, 34, 38, 0) 58%), linear-gradient(180deg, #0E0E10 0%, #121214 100%)',
  },
];

export const DEFAULTS = {
  /** 'dark' (soft dark gray) or 'black' (pitch black), used whenever the colour scheme is dark. */
  darkStyle: 'dark',
  accent: DEFAULT_ACCENT,
  /** 'auto' (the default wallpaper; none in pitch black), 'none', a wallpaper id, or 'custom' (their own picture). */
  wallpaper: 'auto',
  /** For their own picture: how much of the page colour is laid over it (0–80 %), and how much it is blurred (0–40 px). */
  soften: 25,
  blur: 0,
  /** How dates read (AD-26; Rigo's Application Date System): 'bs' Nepali, 'ad' English, or 'both' (BS, then AD in brackets). */
  dateDisplay: 'bs',
  /** Show menu items for features Empora has not built yet (the ones marked "planned"). Off for a calmer menu; turn it
   * on to preview what is coming. */
  showPlanned: false,
};

function clamp(n, lo, hi, fallback) {
  const v = Number(n);
  return Number.isFinite(v) ? Math.min(hi, Math.max(lo, Math.round(v))) : fallback;
}

/** Only known values survive: storage may hold anything (an older version, another tab, a person's own edit). */
export function normalizePrefs(raw) {
  const v = raw && typeof raw === 'object' ? raw : {};
  const wallpaperIds = ['auto', 'none', 'custom', ...WALLPAPERS.map((w) => w.id)];
  return {
    darkStyle: v.darkStyle === 'black' ? 'black' : 'dark',
    accent: ACCENTS.some((a) => a.value === v.accent) ? v.accent : DEFAULTS.accent,
    wallpaper: wallpaperIds.includes(v.wallpaper) ? v.wallpaper : DEFAULTS.wallpaper,
    soften: clamp(v.soften, 0, 80, DEFAULTS.soften),
    blur: clamp(v.blur, 0, 40, DEFAULTS.blur),
    dateDisplay: ['bs', 'ad', 'both'].includes(v.dateDisplay) ? v.dateDisplay : DEFAULTS.dateDisplay,
    showPlanned: v.showPlanned === true,
  };
}

export function readPrefs() {
  try {
    return normalizePrefs(JSON.parse(window.localStorage.getItem(KEY) ?? 'null'));
  } catch {
    return { ...DEFAULTS };
  }
}

export function writePrefs(prefs) {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(normalizePrefs(prefs)));
    return true;
  } catch {
    return false; // storage blocked: the choice lasts for this visit only
  }
}

/** The wallpaper actually shown: which built-in one, the person's picture, or none. */
export function resolveWallpaper(prefs, { dark, hasPicture }) {
  const black = dark && prefs.darkStyle === 'black';
  if (prefs.wallpaper === 'none') return { kind: 'none' };
  if (prefs.wallpaper === 'custom') return hasPicture ? { kind: 'custom' } : { kind: 'none' };
  if (prefs.wallpaper === 'auto') return black ? { kind: 'none' } : { kind: 'preset', preset: WALLPAPERS[0] };
  const preset = WALLPAPERS.find((w) => w.id === prefs.wallpaper);
  return preset ? { kind: 'preset', preset } : { kind: 'none' };
}

// ---------------------------------------------------------------- the person's own picture (IndexedDB)

function openDb() {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === 'undefined') {
      reject(new Error('no IndexedDB'));
      return;
    }
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE);
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error ?? new Error('IndexedDB failed'));
  });
}

async function withStore(mode, fn) {
  const db = await openDb();
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction(STORE, mode);
      const req = fn(tx.objectStore(STORE));
      tx.oncomplete = () => resolve(req?.result);
      tx.onerror = () => reject(tx.error ?? new Error('IndexedDB failed'));
      tx.onabort = () => reject(tx.error ?? new Error('IndexedDB aborted'));
    });
  } finally {
    db.close();
  }
}

/** The old database if this browser has it, or null (opening it never creates it). */
function openLegacyDb() {
  return new Promise((resolve) => {
    if (typeof indexedDB === 'undefined') {
      resolve(null);
      return;
    }
    const req = indexedDB.open(LEGACY_DB);
    // No such database: stop before the browser creates an empty one.
    req.onupgradeneeded = () => req.transaction.abort();
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => resolve(null);
  });
}

/** Move a picture saved under the old database's name into the current one, then delete the old database. */
async function takeLegacyPicture() {
  const db = await openLegacyDb();
  if (!db) return null;
  let blob;
  try {
    blob = await new Promise((resolve) => {
      try {
        const req = db.transaction(STORE, 'readonly').objectStore(STORE).get(PICTURE);
        req.onsuccess = () => resolve(req.result instanceof Blob ? req.result : null);
        req.onerror = () => resolve(null);
      } catch {
        resolve(null);
      }
    });
    if (blob) await savePicture(blob);
  } finally {
    db.close();
  }
  indexedDB.deleteDatabase(LEGACY_DB);
  return blob;
}

/** The saved picture as a Blob, or null. Never throws: a browser without storage simply has no picture. */
export async function loadPicture() {
  try {
    const v = await withStore('readonly', (s) => s.get(PICTURE));
    return v instanceof Blob ? v : await takeLegacyPicture();
  } catch {
    return null;
  }
}

export async function savePicture(blob) {
  await withStore('readwrite', (s) => s.put(blob, PICTURE));
}

export async function deletePicture() {
  try {
    await withStore('readwrite', (s) => s.delete(PICTURE));
  } catch {
    /* nothing saved */
  }
}

/** Why a chosen file cannot be used, in plain words; null when it can. */
export function pictureProblem(file) {
  if (!file) return 'Choose a picture.';
  if (!PICTURE_TYPES.includes(file.type)) return 'Choose a JPEG, PNG, WebP or AVIF picture.';
  if (file.size > PICTURE_MAX_BYTES) return 'That picture is larger than 20 MB. Choose a smaller one.';
  return null;
}

/** The size a picture is drawn at: its own size, or scaled so the long edge is `PICTURE_MAX_EDGE`. */
export function fitWithin(width, height, maxEdge = PICTURE_MAX_EDGE) {
  const scale = Math.min(1, maxEdge / Math.max(width, height, 1));
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) };
}

/**
 * Redraws a chosen picture on a canvas: scaled down to a sensible size and re-encoded, which also drops any location
 * or camera details stored inside the file. Returns the new picture as a Blob.
 */
export async function preparePicture(file) {
  const bitmap = await createImageBitmap(file);
  try {
    const { width, height } = fitWithin(bitmap.width, bitmap.height);
    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    canvas.getContext('2d').drawImage(bitmap, 0, 0, width, height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.86));
    if (!blob) throw new Error('could not encode the picture');
    return blob;
  } finally {
    bitmap.close?.();
  }
}
