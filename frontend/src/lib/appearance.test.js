import { describe, expect, it } from 'vitest';
import { DEFAULTS, fitWithin, normalizePrefs, PICTURE_MAX_BYTES, pictureProblem, resolveWallpaper, WALLPAPERS } from './appearance';

describe('appearance settings', () => {
  it('keeps only known values, whatever storage holds', () => {
    expect(normalizePrefs(null)).toEqual(DEFAULTS);
    expect(normalizePrefs('nonsense')).toEqual(DEFAULTS);
    expect(normalizePrefs({ darkStyle: 'neon', accent: 'chartreuse', wallpaper: '../../etc', soften: 'lots', blur: null })).toEqual(
      DEFAULTS,
    );
    expect(normalizePrefs({ darkStyle: 'black', accent: 'purple', wallpaper: 'phewa', soften: 40, blur: 12 })).toEqual({
      darkStyle: 'black',
      accent: 'purple',
      wallpaper: 'phewa',
      soften: 40,
      blur: 12,
      dateDisplay: 'bs',
      showPlanned: false,
    });
  });

  it('keeps only a known date display', () => {
    expect(normalizePrefs({ dateDisplay: 'both' }).dateDisplay).toBe('both');
    expect(normalizePrefs({ dateDisplay: 'hijri' }).dateDisplay).toBe('bs');
  });

  it('reads show-planned as a strict boolean, off by default', () => {
    expect(normalizePrefs(null).showPlanned).toBe(false);
    expect(normalizePrefs({ showPlanned: true }).showPlanned).toBe(true);
    expect(normalizePrefs({ showPlanned: 'yes' }).showPlanned).toBe(false);
    expect(normalizePrefs({ showPlanned: 1 }).showPlanned).toBe(false);
  });

  it('clamps the sliders', () => {
    expect(normalizePrefs({ soften: 500, blur: -3 })).toMatchObject({ soften: 80, blur: 0 });
    expect(normalizePrefs({ soften: 12.6, blur: 99 })).toMatchObject({ soften: 13, blur: 40 });
  });

  it('shows the default wallpaper, and none in pitch black', () => {
    expect(resolveWallpaper(DEFAULTS, { dark: false, hasPicture: false })).toEqual({ kind: 'preset', preset: WALLPAPERS[0] });
    expect(resolveWallpaper({ ...DEFAULTS, darkStyle: 'black' }, { dark: true, hasPicture: false })).toEqual({ kind: 'none' });
    // Pitch black is a dark style: in the light scheme it changes nothing.
    expect(resolveWallpaper({ ...DEFAULTS, darkStyle: 'black' }, { dark: false, hasPicture: false }).kind).toBe('preset');
  });

  it('honours a chosen wallpaper in every look', () => {
    const prefs = { ...DEFAULTS, darkStyle: 'black', wallpaper: 'dusk' };
    expect(resolveWallpaper(prefs, { dark: true, hasPicture: false }).preset.id).toBe('dusk');
    expect(resolveWallpaper({ ...DEFAULTS, wallpaper: 'none' }, { dark: false, hasPicture: true })).toEqual({ kind: 'none' });
  });

  it('falls back to no wallpaper when the saved picture is gone', () => {
    expect(resolveWallpaper({ ...DEFAULTS, wallpaper: 'custom' }, { dark: false, hasPicture: true })).toEqual({ kind: 'custom' });
    expect(resolveWallpaper({ ...DEFAULTS, wallpaper: 'custom' }, { dark: false, hasPicture: false })).toEqual({ kind: 'none' });
  });

  it('gives every built-in wallpaper a light and a dark form', () => {
    for (const w of WALLPAPERS) {
      expect(w.light).toMatch(/gradient/);
      expect(w.dark).toMatch(/gradient/);
    }
    expect(new Set(WALLPAPERS.map((w) => w.id)).size).toBe(WALLPAPERS.length);
  });
});

describe('a picture of your own', () => {
  it('accepts common picture types only', () => {
    expect(pictureProblem({ type: 'image/jpeg', size: 1000 })).toBeNull();
    expect(pictureProblem({ type: 'image/webp', size: 1000 })).toBeNull();
    expect(pictureProblem({ type: 'image/svg+xml', size: 1000 })).toMatch(/JPEG, PNG, WebP or AVIF/);
    expect(pictureProblem({ type: 'text/html', size: 1000 })).toMatch(/JPEG/);
    expect(pictureProblem(null)).toBe('Choose a picture.');
  });

  it('refuses a file over the size limit', () => {
    expect(pictureProblem({ type: 'image/png', size: PICTURE_MAX_BYTES + 1 })).toMatch(/larger than 20 MB/);
    expect(pictureProblem({ type: 'image/png', size: PICTURE_MAX_BYTES })).toBeNull();
  });

  it('scales a large picture down and never up', () => {
    expect(fitWithin(5120, 2880)).toEqual({ width: 2560, height: 1440 });
    expect(fitWithin(3000, 6000)).toEqual({ width: 1280, height: 2560 });
    expect(fitWithin(800, 600)).toEqual({ width: 800, height: 600 });
    expect(fitWithin(0, 0)).toEqual({ width: 1, height: 1 });
  });
});
