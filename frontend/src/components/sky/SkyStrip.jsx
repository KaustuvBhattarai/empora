import { useComputedColorScheme } from '@mantine/core';
import { useElementSize } from '@mantine/hooks';
import { useEffect, useId, useMemo, useState } from 'react';
import { arcPosition, mistBanks, nepalMinutes, ridgePath, SKIES, skyPhase, starField } from './sky';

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

/**
 * The sky over Nepal at this hour as a strip, behind the greeting on the home pages: the sky's colours, the sun or the
 * moon on a low arc, two ridges of a valley and banks of mist between them, all kept to the far side of the strip, away
 * from the words. `scene` is what `useSky()` returns. Everything is drawn as shapes (SVG), so it is smooth at any size.
 * Decorative: hidden from assistive technology, never in the way of a click, and still when the device asks for
 * reduced motion.
 */
export function SkyStrip({ scene }) {
  const { phase, sky, minutes } = scene;
  const id = `sky-${useId().replace(/[^a-zA-Z0-9-]/g, '')}`;
  const { ref, width, height } = useElementSize();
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

  return (
    <div
      ref={ref}
      className="hj-sky"
      data-phase={phase}
      aria-hidden
      style={{ background: `linear-gradient(180deg, ${sky.strip[0]}, ${sky.strip[1]})` }}
    >
      <div className="hj-sky-strip-art">
        <svg className="hj-sky-art" {...box}>
          <defs>
            <radialGradient id={`${id}-glow`}>
              <stop offset="0" stopColor={sky.glow} />
              <stop offset="0.3" stopColor={sky.glow} stopOpacity="0.45" />
              <stop offset="1" stopColor={sky.glow} stopOpacity="0" />
            </radialGradient>
          </defs>
          {phase === 'night'
            ? stars.map((s, i) => <circle key={i} cx={s.x * w} cy={(s.y / 0.72) * h * 0.8} r={s.r * 0.9} fill="#FFFFFF" opacity={s.o} />)
            : null}
          <path d={`M${cx - rx},${foot} A${rx},${ry} 0 0 1 ${cx + rx},${foot}`} fill="none" stroke={sky.arc} strokeWidth="1" />
          <circle cx={bx} cy={by} r={sun ? 62 : 44} fill={`url(#${id}-glow)`} />
          <circle cx={bx} cy={by} r={sun ? 9 : 7} fill={sun ? '#FFFDF2' : '#F1F4FF'} />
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
            {banks.map((b, i) => (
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
