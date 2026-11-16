import { describe, expect, it } from 'vitest';
import { arcPosition, mistBanks, nepalMinutes, ridgePath, seeded, SKIES, skyPhase, starField } from './sky';

const at = (h, m = 0) => h * 60 + m;

/** WCAG contrast ratio of two #RRGGBB colours. */
function contrast(a, b) {
  const lum = (hex) => {
    const [r, g, bl] = [1, 3, 5]
      .map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
      .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

describe('the sky over Nepal', () => {
  it('reads the clock in Nepal time (UTC+5:45)', () => {
    expect(nepalMinutes(Date.UTC(2026, 10, 16, 0, 0))).toBe(at(5, 45));
    expect(nepalMinutes(Date.UTC(2026, 10, 16, 18, 15))).toBe(0);
  });

  it('follows the day in a light scheme', () => {
    expect(skyPhase(at(5, 30))).toBe('dawn');
    expect(skyPhase(at(12))).toBe('day');
    expect(skyPhase(at(17))).toBe('golden');
    expect(skyPhase(at(18, 30))).toBe('dusk');
    // After dark a light scheme stays in the blue hour: a light card over a night sky would glare.
    expect(skyPhase(at(23))).toBe('dusk');
    expect(skyPhase(at(2))).toBe('dusk');
  });

  it('is always night in a dark scheme', () => {
    for (const m of [at(3), at(9), at(13), at(17, 30), at(21)]) expect(skyPhase(m, true)).toBe('night');
  });

  it('moves the sun by day and the moon by night', () => {
    expect(arcPosition(at(6))).toEqual({ body: 'sun', t: 0 });
    expect(arcPosition(at(12))).toEqual({ body: 'sun', t: 0.5 });
    expect(arcPosition(at(18))).toEqual({ body: 'moon', t: 0 });
    expect(arcPosition(at(0))).toEqual({ body: 'moon', t: 0.5 });
    expect(arcPosition(at(5, 59)).body).toBe('moon');
    expect(arcPosition(at(5, 59)).t).toBeLessThanOrEqual(1);
  });

  it('keeps the greeting readable on every strip', () => {
    for (const [name, sky] of Object.entries(SKIES)) {
      const ink = sky.tone === 'dark' ? '#FFFFFF' : '#1D1D1F';
      for (const stop of sky.strip) expect(contrast(ink, stop), `${name} ${stop}`).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('draws the same scene on every visit', () => {
    const a = seeded(11);
    const b = seeded(11);
    expect([a(), a(), a()]).toEqual([b(), b(), b()]);
    const path = ridgePath({ width: 1200, height: 800, base: 0.9, relief: 0.2, seed: 23 });
    expect(path).toBe(ridgePath({ width: 1200, height: 800, base: 0.9, relief: 0.2, seed: 23 }));
    expect(path.startsWith('M0,800')).toBe(true);
    expect(path.endsWith('L1200,800 Z')).toBe(true);
    expect(path).not.toMatch(/NaN/);
  });

  it('lays the mist on the far side of the strip, the same on every visit', () => {
    const banks = mistBanks();
    expect(banks).toEqual(mistBanks());
    expect(banks.length).toBeGreaterThan(3);
    for (const b of banks) {
      // Clear of the words, which are read on the left third.
      expect(b.x - b.rx).toBeGreaterThan(0.2);
      expect(b.y).toBeGreaterThan(0);
      expect(b.y).toBeLessThan(1);
      expect(b.o).toBeGreaterThan(0);
      expect(b.o).toBeLessThanOrEqual(0.7);
    }
  });

  it('keeps stars inside the sky', () => {
    const stars = starField(60);
    expect(stars).toHaveLength(60);
    for (const s of stars) {
      expect(s.x).toBeGreaterThanOrEqual(0);
      expect(s.x).toBeLessThanOrEqual(1);
      expect(s.y).toBeLessThanOrEqual(0.72);
    }
  });
});
