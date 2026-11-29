import { NPT_OFFSET_MIN } from '../../lib/format';

/**
 * The sky behind the greeting on the home pages: what the sky over Nepal looks like right now. Attendance is about the
 * time of day, and CoreValley's mark is a cloud over a valley, so the scene is that: the sky at this hour, the sun or
 * the moon, a valley's ridges and the mist between them. Pure functions here; components/sky/SkyStrip.jsx draws them.
 */

/** Minutes since midnight in Nepal time. */
export function nepalMinutes(now = Date.now()) {
  const d = new Date(now + NPT_OFFSET_MIN * 60_000);
  return d.getUTCHours() * 60 + d.getUTCMinutes();
}

const DAWN = 5 * 60;
const DAY = 7 * 60 + 15;
const GOLDEN = 16 * 60 + 30;
const DUSK = 18 * 60;

/**
 * The phase of the day: 'dawn', 'day', 'golden' (the hour before sunset), 'dusk' or 'night'. A dark colour scheme
 * always shows the night sky, so dark text is never laid over a bright scene.
 */
export function skyPhase(minutes, dark = false) {
  if (dark) return 'night';
  if (minutes >= DAWN && minutes < DAY) return 'dawn';
  if (minutes >= DAY && minutes < GOLDEN) return 'day';
  if (minutes >= GOLDEN && minutes < DUSK) return 'golden';
  // After dusk a light scheme stays in the blue hour: a light card over a night sky would glare.
  return 'dusk';
}

/**
 * Where the sun (or, at night, the moon) is along its arc: 0 at the left horizon, 0.5 overhead, 1 at the right.
 * The sun crosses between 06:00 and 18:00, the moon between 18:00 and 06:00.
 */
export function arcPosition(minutes) {
  const day = minutes >= 6 * 60 && minutes < 18 * 60;
  const since = day ? minutes - 6 * 60 : (minutes - 18 * 60 + 1440) % 1440;
  return { body: day ? 'sun' : 'moon', t: Math.min(1, Math.max(0, since / 720)) };
}

/**
 * Colours of each phase. `strip`: the sky, top and bottom; the greeting's words are read on it, dark on a light sky and
 * white on a dark one (`tone`), and both stops keep them above 4.5:1. `ridges`: the far and the near ridge. `mist`: the
 * banks of mist between them. `glow`: the light around the sun or the moon. `arc`: the line of its path.
 */
export const SKIES = {
  dawn: {
    strip: ['#86A6DF', '#D3C6E6'],
    ridges: ['#C9BEDD', '#A9A1CC'],
    mist: '#FFF3EA',
    glow: 'rgba(255, 214, 170, 0.95)',
    arc: 'rgba(255, 255, 255, 0.55)',
    tone: 'light',
  },
  day: {
    strip: ['#74BAF5', '#C4E2FB'],
    ridges: ['#CFE2F5', '#AFCBE8'],
    mist: '#FFFFFF',
    glow: 'rgba(255, 252, 235, 0.95)',
    arc: 'rgba(255, 255, 255, 0.6)',
    tone: 'light',
  },
  golden: {
    strip: ['#7FA5DC', '#F0CDB6'],
    ridges: ['#D9C4C9', '#B9A2B5'],
    mist: '#FFF6E6',
    glow: 'rgba(255, 220, 150, 0.95)',
    arc: 'rgba(255, 255, 255, 0.55)',
    tone: 'light',
  },
  dusk: {
    strip: ['#2F4192', '#655EB3'],
    ridges: ['#8E86C2', '#6C66A8'],
    mist: '#F6DDE4',
    glow: 'rgba(255, 236, 214, 0.9)',
    arc: 'rgba(255, 255, 255, 0.4)',
    tone: 'dark',
  },
  night: {
    strip: ['#070B1A', '#1B2752'],
    ridges: ['#1B2545', '#131A33'],
    mist: '#3B4A72',
    glow: 'rgba(214, 226, 255, 0.85)',
    arc: 'rgba(255, 255, 255, 0.16)',
    tone: 'dark',
  },
};

/** A small seeded random number generator (mulberry32), so the scene is the same on every visit. */
export function seeded(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * A ridge line as an SVG path over a `width` × `height` box: a wandering skyline between `base` and `base - relief`
 * (fractions of the height), closed along the bottom. `roughness` adds the small teeth of a far snow range.
 */
export function ridgePath({ width, height, base, relief, seed, steps = 28, roughness = 0.35 }) {
  const rnd = seeded(seed);
  const pts = [];
  let level = rnd();
  for (let i = 0; i <= steps; i++) {
    // A slow swell plus a little jitter: hills, not noise.
    level += (rnd() - 0.5) * 0.55;
    level = Math.min(1, Math.max(0, level));
    const swell = 0.5 + 0.5 * Math.sin((i / steps) * Math.PI * (1.4 + rnd() * 0.2) + seed);
    const y = base - relief * (0.55 * swell + 0.45 * level) - relief * roughness * (rnd() - 0.5) * 0.4;
    pts.push([(i / steps) * width, y * height]);
  }
  let d = `M0,${height} L0,${pts[0][1].toFixed(1)}`;
  for (let i = 1; i < pts.length; i++) {
    const [x0, y0] = pts[i - 1];
    const [x1, y1] = pts[i];
    const mx = ((x0 + x1) / 2).toFixed(1);
    d += ` Q${x0.toFixed(1)},${y0.toFixed(1)} ${mx},${((y0 + y1) / 2).toFixed(1)}`;
  }
  const last = pts[pts.length - 1];
  return `${d} L${last[0].toFixed(1)},${last[1].toFixed(1)} L${width},${height} Z`;
}

/** Seeded star positions as fractions of the box, each with a size and a brightness. */
export function starField(count, seed = 7) {
  const rnd = seeded(seed);
  return Array.from({ length: count }, () => ({
    x: rnd(),
    // More stars high in the sky, fewer near the horizon glow.
    y: rnd() ** 1.6 * 0.72,
    r: 0.5 + rnd() * 1.1,
    o: 0.35 + rnd() * 0.65,
    twinkle: rnd() < 0.18,
  }));
}

/**
 * How bright the stars are, 0 to 1: all of them in the night sky of a dark look, a fainter few in the blue hour of a
 * light look once it is properly dark (19:00 to dawn), none by day.
 */
export function starStrength(phase, minutes) {
  if (phase === 'night') return 1;
  if (phase === 'dusk' && (minutes >= 19 * 60 || minutes < DAWN)) return 0.55;
  return 0;
}

/** A new moon to count from (6 January 2000, 18:14 UTC) and the mean length of the moon's month in days. */
const NEW_MOON_MS = Date.UTC(2000, 0, 6, 18, 14);
const SYNODIC_DAYS = 29.530588853;

/**
 * Where the moon is in its month at an instant, 0 to 1: 0 new, 0.25 first quarter, 0.5 full, 0.75 last quarter. The
 * mean month is within a few hours of the real phases, plenty for a picture.
 */
export function moonPhase(now = Date.now()) {
  const p = ((now - NEW_MOON_MS) / 86_400_000 / SYNODIC_DAYS) % 1;
  return p < 0 ? p + 1 : p;
}

/** The share of the moon's face that is lit at a phase, 0 (new) to 1 (full). */
export function moonLit(phase) {
  return (1 - Math.cos(2 * Math.PI * phase)) / 2;
}

/**
 * The lit part of the moon at a phase as an SVG path, for a disc of radius `r` at (cx, cy): as seen from Nepal, lit
 * on the right while it waxes and on the left while it wanes. The edge of the light is half an ellipse whose width
 * follows the phase: a thin crescent, a half at the quarters, a full disc at full moon.
 */
export function moonPath(cx, cy, r, phase) {
  const k = Math.cos(2 * Math.PI * phase);
  const waxing = phase < 0.5;
  const f = (n) => Number(n.toFixed(2));
  const top = `${f(cx)},${f(cy - r)}`;
  const bottom = `${f(cx)},${f(cy + r)}`;
  // The lit edge of the disc, top to bottom, then the line between light and dark back up to the top.
  const limb = `A${f(r)},${f(r)} 0 0 ${waxing ? 1 : 0} ${bottom}`;
  const edge = `A${f(Math.abs(k) * r)},${f(r)} 0 0 ${waxing === k > 0 ? 0 : 1} ${top}`;
  return `M${top} ${limb} ${edge} Z`;
}

/**
 * Banks of mist for the strip, as fractions of its box: low ones lying along the ridges and thin ones higher up
 * (`high`), all on the far side from the words. Seeded, so the scene is the same on every visit. They are drawn as soft
 * shapes, not as a texture, so they stay smooth at any size.
 */
export function mistBanks(seed = 5) {
  const rnd = seeded(seed);
  const low = Array.from({ length: 4 }, (_, i) => ({
    x: 0.42 + i * 0.17 + (rnd() - 0.5) * 0.06,
    y: 0.7 + (rnd() - 0.5) * 0.1,
    rx: 0.11 + rnd() * 0.07,
    ry: 0.09 + rnd() * 0.05,
    o: 0.42 + rnd() * 0.22,
    high: false,
  }));
  const high = Array.from({ length: 3 }, (_, i) => ({
    x: 0.5 + i * 0.19 + (rnd() - 0.5) * 0.08,
    y: 0.2 + rnd() * 0.16,
    rx: 0.07 + rnd() * 0.06,
    ry: 0.028 + rnd() * 0.02,
    o: 0.22 + rnd() * 0.16,
    high: true,
  }));
  return [...low, ...high];
}
