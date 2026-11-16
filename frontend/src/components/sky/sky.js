import { NPT_OFFSET_MIN } from '../../lib/format';

/**
 * The sky behind the sign-in screens and the greeting on the home page: what the sky over Nepal looks like right now.
 * Attendance is about the time of day, and CoreValley's mark is a cloud over a valley, so the scene is that: the sky
 * at this hour, clouds, and a valley's ridges. Pure functions here; components/sky/SkyScene.jsx draws them.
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
 * Colours of each phase. `sky`: gradient stops, top to horizon. `cloud` and `cloudShade`: the lit and shaded sides of
 * the clouds. `ridges`: far to near. `haze`: the mist at the foot of the scene. `glow`: the light around the sun or moon.
 * `tone`: whether the sky is light or dark, which decides the colour of words laid over it. `strip`: the two stops of
 * the greeting strip on the home pages (PageHeader, greeting), which carries text: on a light sky the text is dark, on
 * a dark sky white, and both stops keep it above 4.5:1.
 */
export const SKIES = {
  dawn: {
    sky: ['#6C93D6', '#A9B4E6', '#EBC1CF', '#FFD9B0'],
    cloud: '#FFF3EA',
    cloudShade: '#E9B9BE',
    ridges: ['#C9BEDD', '#A9A1CC', '#8A86B8'],
    haze: 'rgba(255, 236, 220, 0.9)',
    glow: 'rgba(255, 214, 170, 0.95)',
    arc: 'rgba(255, 255, 255, 0.55)',
    tone: 'light',
    strip: ['#86A6DF', '#D3C6E6'],
  },
  day: {
    sky: ['#69B4F3', '#93CBF8', '#C6E3FB', '#EEF7FE'],
    cloud: '#FFFFFF',
    cloudShade: '#C9DDF0',
    ridges: ['#CFE2F5', '#AFCBE8', '#8DB3D9'],
    haze: 'rgba(255, 255, 255, 0.92)',
    glow: 'rgba(255, 252, 235, 0.95)',
    arc: 'rgba(255, 255, 255, 0.6)',
    tone: 'light',
    strip: ['#74BAF5', '#C4E2FB'],
  },
  golden: {
    sky: ['#5C8FD2', '#A8BBE2', '#F3CFB1', '#FFE0A8'],
    cloud: '#FFF6E6',
    cloudShade: '#EDBE9B',
    ridges: ['#D9C4C9', '#B9A2B5', '#93819F'],
    haze: 'rgba(255, 240, 214, 0.9)',
    glow: 'rgba(255, 220, 150, 0.95)',
    arc: 'rgba(255, 255, 255, 0.55)',
    tone: 'light',
    strip: ['#7FA5DC', '#F0CDB6'],
  },
  dusk: {
    sky: ['#3A4FA8', '#7C74C4', '#D897B4', '#F7B892'],
    cloud: '#F6DDE4',
    cloudShade: '#A58BB8',
    ridges: ['#8E86C2', '#6C66A8', '#4F4B8C'],
    haze: 'rgba(240, 214, 226, 0.82)',
    glow: 'rgba(255, 236, 214, 0.9)',
    arc: 'rgba(255, 255, 255, 0.4)',
    tone: 'dark',
    strip: ['#2F4192', '#655EB3'],
  },
  night: {
    sky: ['#03050C', '#0A1024', '#141D3D', '#243258'],
    cloud: '#3B4A72',
    cloudShade: '#1B2444',
    ridges: ['#1B2545', '#131A33', '#0B1022'],
    haze: 'rgba(16, 22, 44, 0.85)',
    glow: 'rgba(214, 226, 255, 0.85)',
    arc: 'rgba(255, 255, 255, 0.16)',
    tone: 'dark',
    strip: ['#070B1A', '#1B2752'],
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

function hexToRgb(hex) {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

/**
 * Paints a tileable cloud layer into `canvas`: fractal value noise, thresholded into soft cloud shapes and lit from
 * above. The left and right edges match, so two copies side by side drift without a seam, and the layer fades out at
 * its own edges, so no straight line shows where it ends. `shape`: 'bank' gathers toward the bottom of the layer and
 * stays solid there (the layer runs off the foot of the screen); 'band' is densest in the middle and fades at the top
 * and the bottom. `coverage` 0–1: how much of the layer is cloud. `stretch`: wider than tall (high streaks) above 1.
 */
export function paintClouds(canvas, { seed = 1, color, shade, coverage = 0.5, stretch = 1, shape = 'bank', rise = 0.6 }) {
  const w = canvas.width;
  const h = canvas.height;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  const rnd = seeded(seed);
  const period = 8; // lattice cells across the width at the first octave (the noise repeats after this many)
  const octaves = 5;
  const grids = [];
  for (let o = 0; o < octaves; o++) {
    const cols = period * 2 ** o;
    const rows = Math.max(2, Math.ceil((cols * h * stretch) / w) + 2);
    const g = new Float32Array(cols * rows);
    for (let i = 0; i < g.length; i++) g[i] = rnd();
    grids.push({ cols, rows, g });
  }
  const smooth = (t) => t * t * (3 - 2 * t);
  const noise = (o, x, y) => {
    const { cols, rows, g } = grids[o];
    const xi = Math.floor(x);
    const yi = Math.floor(y);
    const tx = smooth(x - xi);
    const ty = smooth(y - yi);
    const x0 = ((xi % cols) + cols) % cols;
    const x1 = (x0 + 1) % cols;
    const y0 = Math.min(rows - 1, Math.max(0, yi));
    const y1 = Math.min(rows - 1, y0 + 1);
    const a = g[y0 * cols + x0];
    const b = g[y0 * cols + x1];
    const c = g[y1 * cols + x0];
    const d = g[y1 * cols + x1];
    return a + (b - a) * tx + (c - a) * ty + (a - b - c + d) * tx * ty;
  };
  const fbm = (u, v) => {
    let sum = 0;
    let amp = 0.5;
    let norm = 0;
    for (let o = 0; o < octaves; o++) {
      const cols = grids[o].cols;
      sum += amp * noise(o, u * cols, (v * cols * h * stretch) / w);
      norm += amp;
      amp *= 0.5;
    }
    return sum / norm;
  };
  const [cr, cg, cb] = hexToRgb(color);
  const [sr, sg, sb] = hexToRgb(shade);
  const img = ctx.createImageData(w, h);
  const px = img.data;
  const cut = 1 - coverage;
  const clamp = (x) => Math.min(1, Math.max(0, x));
  for (let y = 0; y < h; y++) {
    const v = y / h;
    let mask;
    let edge;
    if (shape === 'band') {
      mask = Math.sin(Math.PI * v);
      edge = smooth(clamp(v / 0.32)) * smooth(clamp((1 - v) / 0.32));
    } else {
      mask = smooth(clamp((v - (1 - rise)) / rise));
      edge = smooth(clamp(v / 0.4));
    }
    if (edge <= 0) continue;
    for (let x = 0; x < w; x++) {
      const u = x / w;
      const n = fbm(u, v);
      const density = n * (0.55 + 0.6 * mask);
      const alpha = clamp((density - cut * 0.62) / 0.16) * edge;
      if (alpha <= 0.003) continue;
      // Light from above: where the cloud above this point is thinner, this point is lit.
      const above = fbm(u, v - 0.035);
      const lit = Math.min(1, Math.max(0, 0.62 + (n - above) * 5.5));
      const i = (y * w + x) * 4;
      px[i] = sr + (cr - sr) * lit;
      px[i + 1] = sg + (cg - sg) * lit;
      px[i + 2] = sb + (cb - sb) * lit;
      px[i + 3] = alpha * 255;
    }
  }
  ctx.putImageData(img, 0, 0);
}
