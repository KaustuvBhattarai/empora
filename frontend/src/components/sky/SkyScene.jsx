import { useComputedColorScheme } from '@mantine/core';
import { useElementSize } from '@mantine/hooks';
import { useEffect, useMemo, useRef, useState } from 'react';
import { arcPosition, nepalMinutes, paintClouds, ridgePath, SKIES, skyPhase, starField } from './sky';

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
 * One drifting layer of clouds: the texture is painted once into a canvas, copied into a second one beside it, and
 * the pair slides left by one canvas width, forever, without a seam. `duration` 0 keeps it still.
 */
function CloudLayer({ className, seed, color, shade, coverage, stretch, shape, rise, width = 1024, height = 384, duration = 240 }) {
  // Half the texture on a phone: a quarter of the painting, and the clouds are soft enough not to show it.
  const half = typeof window !== 'undefined' && window.innerWidth < 640;
  const cw = half ? width / 2 : width;
  const ch = half ? height / 2 : height;
  const a = useRef(null);
  const b = useRef(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let cancelled = false;
    // After the first paint: the sign-in form must never wait for the scenery.
    const run = () => {
      if (cancelled || !a.current || !b.current) return;
      paintClouds(a.current, { seed, color, shade, coverage, stretch, shape, rise });
      b.current.getContext('2d')?.drawImage(a.current, 0, 0);
      setReady(true);
    };
    const idle = window.requestIdleCallback ? window.requestIdleCallback(run, { timeout: 400 }) : window.setTimeout(run, 60);
    return () => {
      cancelled = true;
      if (window.cancelIdleCallback && window.requestIdleCallback) window.cancelIdleCallback(idle);
      else window.clearTimeout(idle);
    };
  }, [seed, color, shade, coverage, stretch, shape, rise]);
  return (
    <div className={`hj-sky-clouds ${className}`} data-ready={ready || undefined} style={{ animationDuration: duration ? `${duration}s` : undefined }}>
      <canvas ref={a} width={cw} height={ch} />
      <canvas ref={b} width={cw} height={ch} />
    </div>
  );
}

/**
 * The sky over Nepal at this hour, behind the sign-in screens: a gradient for the time of day, the sun or the moon on
 * its arc, a valley's ridges and drifting clouds (CoreValley's mark is a cloud over a valley). `scene` is what
 * `useSky()` returns. Decorative: hidden from assistive technology, never in the way of a click, and still when the
 * device asks for reduced motion.
 */
export function SkyScene({ scene }) {
  const { phase, sky, minutes } = scene;
  const { ref, width, height } = useElementSize();
  const w = Math.max(320, Math.round(width) || 1440);
  const h = Math.max(320, Math.round(height) || 900);

  // The path of the sun and the moon: half an ellipse that rises from the ridges at one edge of the screen, clears the
  // top of the card and sets at the other edge. An ellipse, not a circle, so it fits a phone as well as a wide screen.
  const horizon = 0.8 * h;
  const cx = w / 2;
  const rx = 0.46 * w;
  const ry = 0.67 * h;
  const { body, t } = arcPosition(minutes);
  const bx = cx - rx * Math.cos(Math.PI * t);
  const by = horizon - ry * Math.sin(Math.PI * t);

  const ridges = useMemo(
    () => [
      ridgePath({ width: w, height: h, base: 0.86, relief: 0.2, seed: 11, steps: 34, roughness: 1 }),
      ridgePath({ width: w, height: h, base: 0.93, relief: 0.15, seed: 23, steps: 22, roughness: 0.5 }),
      ridgePath({ width: w, height: h, base: 1.0, relief: 0.12, seed: 37, steps: 16, roughness: 0.3 }),
    ],
    [w, h],
  );
  const stars = useMemo(() => starField(110), []);
  const night = phase === 'night';

  return (
    <div
      ref={ref}
      className="hj-sky"
      data-phase={phase}
      aria-hidden
      style={{
        background: `linear-gradient(180deg, ${sky.sky[0]} 0%, ${sky.sky[1]} 34%, ${sky.sky[2]} 66%, ${sky.sky[3]} 100%)`,
      }}
    >
      <svg className="hj-sky-art" viewBox={`0 0 ${w} ${h}`} width={w} height={h} preserveAspectRatio="none">
        <defs>
          <radialGradient id="hj-sky-glow">
            <stop offset="0" stopColor={sky.glow} />
            <stop offset="0.25" stopColor={sky.glow} stopOpacity="0.5" />
            <stop offset="1" stopColor={sky.glow} stopOpacity="0" />
          </radialGradient>
        </defs>
        {night
          ? stars.map((s, i) => (
              <circle
                key={i}
                className={s.twinkle ? 'hj-sky-twinkle' : undefined}
                style={s.twinkle ? { animationDelay: `${(i % 7) * 0.9}s` } : undefined}
                cx={s.x * w}
                cy={s.y * h}
                r={s.r}
                fill="#FFFFFF"
                opacity={s.o}
              />
            ))
          : null}
        <ellipse cx={cx} cy={horizon} rx={rx} ry={ry} fill="none" stroke={sky.arc} strokeWidth="1" />
        <ellipse cx={cx} cy={horizon} rx={rx * 0.72} ry={ry * 0.72} fill="none" stroke={sky.arc} strokeWidth="1" opacity="0.6" />
        <circle cx={bx} cy={by} r={body === 'sun' ? 120 : 84} fill="url(#hj-sky-glow)" />
        <circle cx={bx} cy={by} r={body === 'sun' ? 13 : 10} fill={body === 'sun' ? '#FFFDF2' : '#F1F4FF'} />
        <path d={ridges[0]} fill={sky.ridges[0]} />
      </svg>
      <CloudLayer className="hj-sky-clouds-high" seed={5} color={sky.cloud} shade={sky.cloud} coverage={0.4} stretch={3.2} shape="band" height={256} duration={420} />
      <svg className="hj-sky-art" viewBox={`0 0 ${w} ${h}`} width={w} height={h} preserveAspectRatio="none">
        <path d={ridges[1]} fill={sky.ridges[1]} />
      </svg>
      <CloudLayer className="hj-sky-clouds-mid" seed={19} color={sky.cloud} shade={sky.cloudShade} coverage={0.62} shape="band" duration={300} />
      <svg className="hj-sky-art" viewBox={`0 0 ${w} ${h}`} width={w} height={h} preserveAspectRatio="none">
        {/* The light again, over the clouds: a low sun still warms the cloud bank it is behind. */}
        <circle cx={bx} cy={by} r={body === 'sun' ? 210 : 130} fill="url(#hj-sky-glow)" opacity="0.5" />
        <path d={ridges[2]} fill={sky.ridges[2]} />
      </svg>
      <CloudLayer className="hj-sky-clouds-front" seed={41} color={sky.cloud} shade={sky.cloudShade} coverage={0.66} rise={0.62} duration={200} />
      <div className="hj-sky-haze" style={{ background: `linear-gradient(180deg, transparent, ${sky.haze})` }} />
    </div>
  );
}

/**
 * The same sky as a strip, behind the greeting on the home pages: the upper sky of this hour, with the sun or moon on
 * a low arc, a ridge and one band of cloud kept to the far side of the strip, away from the words.
 */
export function SkyStrip({ scene }) {
  const { phase, sky, minutes } = scene;
  const { ref, width, height } = useElementSize();
  const w = Math.max(240, Math.round(width) || 1100);
  const h = Math.max(72, Math.round(height) || 140);
  const cx = w * 0.72;
  const rx = Math.min(w * 0.27, 320);
  const foot = h * 0.96;
  const ry = h * 0.72;
  const { body, t } = arcPosition(minutes);
  const bx = cx - rx * Math.cos(Math.PI * t);
  const by = foot - ry * Math.sin(Math.PI * t);
  const ridges = useMemo(
    () => [
      ridgePath({ width: w, height: h, base: 1.04, relief: 0.5, seed: 11, steps: 34, roughness: 1 }),
      ridgePath({ width: w, height: h, base: 1.1, relief: 0.4, seed: 37, steps: 18, roughness: 0.4 }),
    ],
    [w, h],
  );
  const stars = useMemo(() => starField(54, 3), []);
  return (
    <div
      ref={ref}
      className="hj-sky hj-sky-strip"
      data-phase={phase}
      aria-hidden
      style={{ background: `linear-gradient(180deg, ${sky.strip[0]}, ${sky.strip[1]})` }}
    >
      <div className="hj-sky-strip-art">
        <svg className="hj-sky-art" viewBox={`0 0 ${w} ${h}`} width={w} height={h} preserveAspectRatio="none">
          <defs>
            <radialGradient id="hj-strip-glow">
              <stop offset="0" stopColor={sky.glow} />
              <stop offset="0.3" stopColor={sky.glow} stopOpacity="0.45" />
              <stop offset="1" stopColor={sky.glow} stopOpacity="0" />
            </radialGradient>
          </defs>
          {phase === 'night'
            ? stars.map((s, i) => <circle key={i} cx={s.x * w} cy={(s.y / 0.72) * h * 0.8} r={s.r * 0.9} fill="#FFFFFF" opacity={s.o} />)
            : null}
          <path d={`M${cx - rx},${foot} A${rx},${ry} 0 0 1 ${cx + rx},${foot}`} fill="none" stroke={sky.arc} strokeWidth="1" />
          <circle cx={bx} cy={by} r={body === 'sun' ? 62 : 44} fill="url(#hj-strip-glow)" />
          <circle cx={bx} cy={by} r={body === 'sun' ? 9 : 7} fill={body === 'sun' ? '#FFFDF2' : '#F1F4FF'} />
          <path d={ridges[0]} fill={sky.ridges[0]} opacity="0.85" />
        </svg>
        <CloudLayer className="hj-sky-clouds-strip" seed={41} color={sky.cloud} shade={sky.cloudShade} coverage={0.6} shape="band" width={768} height={192} duration={260} />
        <svg className="hj-sky-art" viewBox={`0 0 ${w} ${h}`} width={w} height={h} preserveAspectRatio="none">
          <path d={ridges[1]} fill={sky.ridges[1]} opacity="0.9" />
        </svg>
      </div>
    </div>
  );
}
