import { MantineProvider, useComputedColorScheme, useMantineColorScheme } from '@mantine/core';
import { createContext, Fragment, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import {
  deletePicture,
  loadPicture,
  normalizePrefs,
  pictureProblem,
  preparePicture,
  readPrefs,
  resolveWallpaper,
  savePicture,
  writePrefs,
} from '../lib/appearance';
import { setDateDisplay } from '../lib/format';
import { createEmporaTheme, cssVariablesResolver } from '../theme';

const AppearanceContext = createContext(null);

/** The page colour behind everything, for the browser's own chrome on phones (the theme-color meta). */
const PAGE_COLOR = { light: '#F2F2F7', dark: '#1C1C1E', black: '#000000' };

/**
 * Puts the person's choices on the document: the pitch-black style and the wallpaper are attributes and variables on
 * <html> that styles.css reads. Runs inside MantineProvider because it needs the scheme actually shown.
 */
function AppearanceEffects({ prefs, pictureUrl }) {
  const scheme = useComputedColorScheme('light', { getInitialValueInEffect: false });
  const dark = scheme === 'dark';
  useEffect(() => {
    const root = document.documentElement;
    const black = dark && prefs.darkStyle === 'black';
    if (black) root.setAttribute('data-hj-dark', 'black');
    else root.removeAttribute('data-hj-dark');

    const shown = resolveWallpaper(prefs, { dark, hasPicture: !!pictureUrl });
    root.setAttribute('data-hj-wallpaper', shown.kind);
    if (shown.kind === 'preset') root.style.setProperty('--hj-wallpaper', dark ? shown.preset.dark : shown.preset.light);
    else if (shown.kind === 'custom') root.style.setProperty('--hj-wallpaper', `url("${pictureUrl}") center / cover no-repeat`);
    else root.style.removeProperty('--hj-wallpaper');
    root.style.setProperty('--hj-wallpaper-soften', shown.kind === 'custom' ? String(prefs.soften / 100) : '0');
    root.style.setProperty('--hj-wallpaper-blur', shown.kind === 'custom' ? `${prefs.blur}px` : '0px');

    const color = black ? PAGE_COLOR.black : dark ? PAGE_COLOR.dark : PAGE_COLOR.light;
    for (const meta of document.querySelectorAll('meta[name="theme-color"]')) meta.setAttribute('content', color);
  }, [dark, prefs, pictureUrl]);
  return null;
}

/**
 * The app's look for this person: MantineProvider with the theme of their accent colour, plus their dark style and
 * wallpaper (lib/appearance, kept in this browser only). `useAppearance()` reads and changes them.
 */
export function AppearanceProvider({ children }) {
  const [prefs, setPrefs] = useState(readPrefs);
  const [pictureUrl, setPictureUrl] = useState(null);
  const theme = useMemo(() => createEmporaTheme(prefs.accent), [prefs.accent]);
  // Dates read by the chosen system (AD-26). Set while rendering, so everything drawn below already uses it; the pages
  // are drawn again under a new key when the choice changes.
  setDateDisplay(prefs.dateDisplay);

  // Their own picture, if one is saved. The object URL lives as long as this picture is the one shown.
  useEffect(() => {
    let alive = true;
    let url = null;
    loadPicture().then((blob) => {
      if (!alive || !blob) return;
      url = URL.createObjectURL(blob);
      setPictureUrl(url);
    });
    return () => {
      alive = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, []);

  // Another tab changed the settings: follow it.
  useEffect(() => {
    const onStorage = (e) => {
      if (e.key === 'hj-appearance') setPrefs(readPrefs());
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, []);

  const update = useCallback((patch) => {
    setPrefs((cur) => {
      const next = normalizePrefs({ ...cur, ...patch });
      writePrefs(next);
      return next;
    });
  }, []);

  /** Saves a chosen picture and shows it. Returns a problem in plain words, or null. */
  const choosePicture = useCallback(
    async (file) => {
      const problem = pictureProblem(file);
      if (problem) return problem;
      let blob;
      try {
        blob = await preparePicture(file);
      } catch {
        return 'That picture could not be read. Try another one.';
      }
      let saved = true;
      try {
        await savePicture(blob);
      } catch {
        saved = false; // private window or storage blocked: show it for this visit only
      }
      setPictureUrl((old) => {
        if (old) URL.revokeObjectURL(old);
        return URL.createObjectURL(blob);
      });
      update({ wallpaper: 'custom' });
      return saved ? null : 'Your browser did not let Empora keep the picture, so it will be gone when you close this tab.';
    },
    [update],
  );

  const removePicture = useCallback(async () => {
    await deletePicture();
    setPictureUrl((old) => {
      if (old) URL.revokeObjectURL(old);
      return null;
    });
    setPrefs((cur) => {
      const next = normalizePrefs({ ...cur, wallpaper: cur.wallpaper === 'custom' ? 'auto' : cur.wallpaper });
      writePrefs(next);
      return next;
    });
  }, []);

  const value = useMemo(
    () => ({ prefs, update, pictureUrl, choosePicture, removePicture }),
    [prefs, update, pictureUrl, choosePicture, removePicture],
  );

  return (
    <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver} defaultColorScheme="auto">
      <AppearanceContext.Provider value={value}>
        <AppearanceEffects prefs={prefs} pictureUrl={pictureUrl} />
        <Fragment key={prefs.dateDisplay}>{children}</Fragment>
      </AppearanceContext.Provider>
    </MantineProvider>
  );
}

export function useAppearance() {
  const ctx = useContext(AppearanceContext);
  if (!ctx) throw new Error('useAppearance must be used inside AppearanceProvider');
  return ctx;
}

/** The look on screen right now: 'light', 'dark' or 'black' ("Match my device" already worked out). */
export function useShownLook() {
  const dark = useComputedColorScheme('light', { getInitialValueInEffect: false }) === 'dark';
  const { prefs } = useAppearance();
  return dark ? (prefs.darkStyle === 'black' ? 'black' : 'dark') : 'light';
}

/**
 * The four looks a person switches between: light, dark, pitch black, or whatever the device uses. "Black" is the dark
 * scheme with the pitch-black style; with "Match my device" the dark style last chosen is used when the device is dark.
 */
export function useLook() {
  const { colorScheme, setColorScheme } = useMantineColorScheme();
  const { prefs, update } = useAppearance();
  const look = colorScheme === 'dark' ? (prefs.darkStyle === 'black' ? 'black' : 'dark') : colorScheme;
  const setLook = useCallback(
    (next) => {
      if (next === 'black') {
        update({ darkStyle: 'black' });
        setColorScheme('dark');
      } else if (next === 'dark') {
        update({ darkStyle: 'dark' });
        setColorScheme('dark');
      } else setColorScheme(next === 'light' ? 'light' : 'auto');
    },
    [setColorScheme, update],
  );
  return [look, setLook];
}
