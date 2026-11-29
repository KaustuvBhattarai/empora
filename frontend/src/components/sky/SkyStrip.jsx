import { useComputedColorScheme } from '@mantine/core';
import { useElementSize, useReducedMotion } from '@mantine/hooks';
import { useEffect, useId, useMemo, useRef, useState } from 'react';
import {
  arcPosition,
  mistBanks,
  moonLit,
  moonPath,
  moonPhase,
  nepalMinutes,
  ridgePath,
  SKIES,
  skyPhase,
  starField,
  starStrength,
} from './sky';

/** Nepal time in minutes since midnight, refreshed every minute so the scene follows the day. */
export function useNepalMinutes() {
  const [minutes, setMinutes] = useState(() => nepalMinutes());
  useEffect(() => {
    const id = setInterval(() => setMinutes(nepalMinutes()), 60_000);
    return () => clearInterval(id);
  }, []);
  return minutes;
}

/** The phase of the day for the scheme in use ('dawn', 'day', 'golden', 'dusk', 'night') and its colours. */
export function useSky() {
  const dark = useComputedColorScheme('light', { getInitialValueInEffect: false }) === 'dark';
  const minutes = useNepalMinutes();
  const phase = skyPhase(minutes, dark);
  return { phase, sky: SKIES[phase], minutes, dark };
}

// Slow, endless motions of whole layers (a finished picture moved or faded, so nothing is redrawn): the high clouds
// drift across, and two sets of stars breathe out of step with each other.
const DRIFT = [{ transform: 'translateX(18px)' }, { transform: 'translateX(-22px)' }];
const TWINKLE = [{ opacity: 1 }, { opacity: 0.3 }];

/** Runs `keyframes` on the element back and forth for ever, unless the device asks for reduced motion. */
function useLoop(ref, keyframes, duration, delay, on) {
  useEffect(() => {
    const el = ref.current;
    if (!on || !el || typeof el.animate !== 'function') return undefined;
    const run = el.animate(keyframes, { duration, delay, direction: 'alternate', iterations: Infinity, easing: 'ease-in-out' });
    return () => run.cancel();
  }, [ref, keyframes, duration, delay, on]);
}

/**
 * The sky over Nepal at this hour as a strip, behind the greeting on the home pages: the sky's colours, the sun or the
 * moon (in its real phase for the date) on a low arc with a soft glow, faint stars once it is dark, two ridges of a
 * valley and banks of mist between them, all kept to the far side of the strip, away from the words. `scene` is what
 * `useSky()` returns. Everything is drawn as shapes (SVG), so it is smooth at any size.
 * Decorative: hidden from assistive technology, never in the way of a click, and still when the device asks for
 * reduced motion.
 */
export function SkyStrip({ scene }) {
  const { phase, sky, minutes } = scene;
  const id = `sky-${useId().replace(/[^a-zA-Z0-9-]/g, '')}`;
  const { ref, width, height } = useElementSize();
  const reduced = useReducedMotion(false, { getInitialValueInEffect: false });
  const w = Math.max(240, Math.round(width) || 1100);
  const h = Math.max(72, Math.round(height) || 140);

  // The path of the sun and the moon: a low arc over the ridges.
  const cx = w * 0.72;
  const rx = Math.min(w * 0.27, 320);
  const foot = h * 0.96;
  const ry = h * 0.72;
  const { body, t } = arcPosition(minutes);
  const bx = cx - rx * Math.cos(Math.PI * t);
  const by = foot - ry * Math.sin(Math.PI * t);
  const sun = body === 'sun';
  // The moon's phase moves slowly; working it out again as the minutes pass keeps it true past midnight.
  const lunar = useMemo(() => moonPhase(), [minutes]); // eslint-disable-line react-hooks/exhaustive-deps
  // Its light: a thin crescent glows less than a full moon.
  const shine = sun ? 1 : 0.35 + 0.65 * moonLit(lunar);
  const moonR = 9;

  const ridges = useMemo(
    () => [
      ridgePath({ width: w, height: h, base: 1.04, relief: 0.5, seed: 11, steps: 34, roughness: 1 }),
      ridgePath({ width: w, height: h, base: 1.1, relief: 0.4, seed: 37, steps: 18, roughness: 0.4 }),
    ],
    [w, h],
  );
  const stars = useMemo(() => starField(54, 3), []);
  const banks = useMemo(() => mistBanks(), []);
  const box = { viewBox: `0 0 ${w} ${h}`, width: w, height: h, preserveAspectRatio: 'none' };

  // Stars: the steady ones, and two sets that breathe. In the blue hour of a light look only the brighter half shows.
  const strength = starStrength(phase, minutes);
  const shown = strength ? stars.filter((s) => phase === 'night' || s.o > 0.6) : [];
  const starSets = [
    shown.filter((s) => !s.twinkle),
    shown.filter((s, i) => s.twinkle && i % 2 === 0),
    shown.filter((s, i) => s.twinkle && i % 2 === 1),
  ];
  const twinkleA = useRef(null);
  const twinkleB = useRef(null);
  const high = useRef(null);
  const moving = !reduced && strength > 0;
  useLoop(twinkleA, TWINKLE, 5200, -1800, moving);
  useLoop(twinkleB, TWINKLE, 7400, -4100, moving);
  useLoop(high, DRIFT, 110_000, -30_000, !reduced);
  const starLayer = (set, layerRef, key) => (
    <svg key={key} ref={layerRef} className="hj-sky-art" {...box}>
      {set.map((s, i) => (
        <circle key={i} cx={s.x * w} cy={(s.y / 0.72) * h * 0.8} r={s.r * 0.9} fill="#FFFFFF" opacity={s.o * strength} />
      ))}
    </svg>
  );

  return (
    <div
      ref={ref}
      className="hj-sky"
      data-phase={phase}
      aria-hidden
      style={{ background: `linear-gradient(180deg, ${sky.strip[0]}, ${sky.strip[1]})` }}
    >
      <div className="hj-sky-strip-art">
        {strength
          ? [starLayer(starSets[0], null, 'still'), starLayer(starSets[1], twinkleA, 'a'), starLayer(starSets[2], twinkleB, 'b')]
          : null}
        <svg className="hj-sky-art" {...box}>
          <defs>
            <radialGradient id={`${id}-glow`}>
              <stop offset="0" stopColor={sky.glow} />
              <stop offset="0.3" stopColor={sky.glow} stopOpacity="0.45" />
              <stop offset="1" stopColor={sky.glow} stopOpacity="0" />
            </radialGradient>
            {/* A wide, faint halo around the glow, as light spreads in a hazy valley. */}
            <radialGradient id={`${id}-halo`}>
              <stop offset="0" stopColor={sky.glow} stopOpacity="0.42" />
              <stop offset="0.4" stopColor={sky.glow} stopOpacity="0.14" />
              <stop offset="1" stopColor={sky.glow} stopOpacity="0" />
            </radialGradient>
            <radialGradient id={`${id}-sun`} cx="0.4" cy="0.38" r="0.65">
              <stop offset="0" stopColor="#FFFFFF" />
              <stop offset="1" stopColor="#FFF1CF" />
            </radialGradient>
          </defs>
          <path d={`M${cx - rx},${foot} A${rx},${ry} 0 0 1 ${cx + rx},${foot}`} fill="none" stroke={sky.arc} strokeWidth="1" />
          <circle cx={bx} cy={by} r={sun ? 150 : 104} fill={`url(#${id}-halo)`} opacity={shine} />
          <circle cx={bx} cy={by} r={sun ? 62 : 44} fill={`url(#${id}-glow)`} opacity={shine} />
          {sun ? (
            <circle cx={bx} cy={by} r={10} fill={`url(#${id}-sun)`} />
          ) : (
            <>
              {/* The whole moon faintly (earthshine), and its lit part in the phase of tonight. */}
              <circle cx={bx} cy={by} r={moonR} fill="#F1F4FF" opacity="0.16" />
              <path d={moonPath(bx, by, moonR, lunar)} fill="#F4F6FF" />
            </>
          )}
          <path d={ridges[0]} fill={sky.ridges[0]} opacity="0.85" />
        </svg>
        {/* The mist is its own layer, so its slow drift moves a finished picture and never repaints the blur. */}
        <svg className="hj-sky-art hj-sky-mist" {...box}>
          <defs>
            <filter id={`${id}-soft`} x="-20%" y="-60%" width="140%" height="220%">
              <feGaussianBlur stdDeviation={Math.max(5, h * 0.07)} />
            </filter>
          </defs>
          <g filter={`url(#${id}-soft)`} fill={sky.mist}>
            {banks
              .filter((b) => !b.high)
              .map((b, i) => (
                <ellipse key={i} cx={b.x * w} cy={b.y * h} rx={b.rx * w} ry={b.ry * h} opacity={b.o} />
              ))}
          </g>
        </svg>
        {/* The thin high clouds drift more slowly and the other way, so the valley has depth. */}
        <svg ref={high} className="hj-sky-art" style={{ overflow: 'visible' }} {...box}>
          <defs>
            <filter id={`${id}-wisp`} x="-30%" y="-200%" width="160%" height="500%">
              <feGaussianBlur stdDeviation={Math.max(6, h * 0.1)} />
            </filter>
          </defs>
          <g filter={`url(#${id}-wisp)`} fill={sky.mist}>
            {banks
              .filter((b) => b.high)
              .map((b, i) => (
                <ellipse key={i} cx={b.x * w} cy={b.y * h} rx={b.rx * w} ry={b.ry * h} opacity={b.o} />
              ))}
          </g>
        </svg>
        <svg className="hj-sky-art" {...box}>
          <path d={ridges[1]} fill={sky.ridges[1]} opacity="0.9" />
        </svg>
      </div>
    </div>
  );
}
