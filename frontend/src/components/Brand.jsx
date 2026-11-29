import { useId } from 'react';
import { BRANDMARK, EMPORA_ICON, EMPORA_WORDMARK, WORDMARK } from './brandPaths';

/** An id for the gradients of one drawing: two logos on a page must not share them. */
function useDrawingId(prefix) {
  return `${prefix}-${useId().replace(/[^a-zA-Z0-9-]/g, '')}`;
}

/**
 * The Empora app icon: a capital E drawn as the day (the left half of a ring, the horizon across it, the sun at the
 * head of the top arm) on a tile of Apple's system blue deepening to indigo. It keeps its own colours in every look,
 * as an app icon does. From 48 px up it has the finish of the installed icon: a lit rim and the E lifted off the tile
 * by a soft shadow. Decorative unless given a `title`.
 */
export function EmporaIcon({ size = 24, title, style }) {
  const id = useDrawingId('empora');
  const { viewBox, tile, e, stroke, sun, colors: c } = EMPORA_ICON;
  const fine = size >= 48;
  return (
    <svg
      viewBox={viewBox}
      width={size}
      height={size}
      role={title ? 'img' : undefined}
      aria-hidden={title ? undefined : true}
      aria-label={title}
      focusable="false"
      style={{ display: 'block', flex: 'none', ...style }}
    >
      <defs>
        <linearGradient id={`${id}-bg`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={c.top} />
          <stop offset="1" stopColor={c.foot} />
        </linearGradient>
        <radialGradient id={`${id}-sheen`} cx="0.5" cy="0" r="0.9">
          <stop offset="0" stopColor="#FFFFFF" stopOpacity="0.2" />
          <stop offset="1" stopColor="#FFFFFF" stopOpacity="0" />
        </radialGradient>
        <linearGradient id={`${id}-ink`} gradientUnits="userSpaceOnUse" x1="0" y1="256" x2="0" y2="800">
          <stop offset="0" stopColor={c.ink} />
          <stop offset="1" stopColor={c.inkFoot} />
        </linearGradient>
        <radialGradient id={`${id}-sun`}>
          <stop offset="0" stopColor={c.sunCore} />
          <stop offset="0.7" stopColor={c.sun} />
          <stop offset="1" stopColor={c.sunEdge} />
        </radialGradient>
        {fine ? (
          <>
            <linearGradient id={`${id}-rim`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#FFFFFF" stopOpacity="0.42" />
              <stop offset="0.5" stopColor="#FFFFFF" stopOpacity="0.08" />
              <stop offset="1" stopColor="#FFFFFF" stopOpacity="0.16" />
            </linearGradient>
            <clipPath id={`${id}-clip`}>
              <path d={tile} />
            </clipPath>
            <filter id={`${id}-lift`} x="-20%" y="-20%" width="140%" height="150%" colorInterpolationFilters="sRGB">
              <feGaussianBlur in="SourceAlpha" stdDeviation="16" />
              <feOffset dy="14" result="shade" />
              <feFlood floodColor="#0A2470" floodOpacity="0.3" />
              <feComposite in2="shade" operator="in" />
              <feMerge>
                <feMergeNode />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
          </>
        ) : null}
      </defs>
      <path d={tile} fill={`url(#${id}-bg)`} />
      <path d={tile} fill={`url(#${id}-sheen)`} />
      {fine ? <path d={tile} fill="none" stroke={`url(#${id}-rim)`} strokeWidth="6" clipPath={`url(#${id}-clip)`} /> : null}
      <g filter={fine ? `url(#${id}-lift)` : undefined}>
        <path d={e} fill="none" stroke={`url(#${id}-ink)`} strokeWidth={stroke} strokeLinecap="round" strokeLinejoin="round" />
        <circle cx={sun.cx} cy={sun.cy} r={sun.r} fill={`url(#${id}-sun)`} />
      </g>
    </svg>
  );
}

/** The word "Empora" in the text colour (Outfit Medium, drawn as outlines). `cap` is the height of its capital in px. */
export function EmporaWordmark({ cap = 12 }) {
  const { viewBox, width, height, cap: capUnits, paths } = EMPORA_WORDMARK;
  const scale = cap / capUnits;
  return (
    <svg
      viewBox={viewBox}
      width={Math.round(width * scale * 10) / 10}
      height={Math.round(height * scale * 10) / 10}
      aria-hidden
      focusable="false"
      style={{ display: 'block', flex: 'none' }}
    >
      <g fill="currentColor">
        {paths.map((d) => (
          <path key={d.slice(0, 24)} d={d} />
        ))}
      </g>
    </svg>
  );
}

/**
 * The product lockup: the Empora icon, and the word beside it with its capitals half as tall as the icon and centred
 * on it. `height` is the icon's height; `wordmark={false}` leaves the word out. The lockup is an image named "Empora";
 * inside a link, give the link its own name ("Empora home") and pass `decorative`. CoreValley, which makes Empora, is
 * credited where the product introduces itself (the sign-in screens), with `CoreValleyLogo`.
 */
export function Brand({ height = 22, wordmark = true, decorative = false }) {
  return (
    <span
      role={decorative ? undefined : 'img'}
      aria-label={decorative ? undefined : 'Empora'}
      aria-hidden={decorative ? true : undefined}
      style={{ display: 'inline-flex', alignItems: 'center', gap: Math.round(height * 0.36), color: 'inherit' }}
    >
      <EmporaIcon size={height} />
      {wordmark ? <EmporaWordmark cap={height / 2} /> : null}
    </span>
  );
}

/** The CoreValley brand mark (cloud and valley) in its fixed green gradient. Decorative unless given a `title`. */
export function Brandmark({ size = 24, title }) {
  const id = useDrawingId('cvmark');
  const g = BRANDMARK.gradient;
  return (
    <svg
      viewBox={BRANDMARK.viewBox}
      width={Math.round((size * 860) / 600)}
      height={size}
      role={title ? 'img' : undefined}
      aria-hidden={title ? undefined : true}
      aria-label={title}
      focusable="false"
      style={{ display: 'block', flex: 'none' }}
    >
      <defs>
        <linearGradient id={id} gradientUnits="userSpaceOnUse" x1={g.x1} y1={g.y1} x2={g.x2} y2={g.y2}>
          <stop offset="0" stopColor={g.from} />
          <stop offset="1" stopColor={g.to} />
        </linearGradient>
      </defs>
      <g fill={`url(#${id})`}>
        {BRANDMARK.paths.map((d) => (
          <path key={d.slice(0, 24)} d={d} />
        ))}
      </g>
    </svg>
  );
}

/** The "corevalley" lettering: "core" in the text colour, "valley" in the logo's green. Always decorative. */
export function Wordmark({ height = 14 }) {
  return (
    <svg
      viewBox={WORDMARK.viewBox}
      width={Math.round((height * 816) / 125)}
      height={height}
      aria-hidden
      focusable="false"
      style={{ display: 'block', flex: 'none' }}
    >
      <g fill="currentColor">
        {WORDMARK.core.map((d) => (
          <path key={d.slice(0, 24)} d={d} />
        ))}
      </g>
      <g fill={WORDMARK.green}>
        {WORDMARK.valley.map((d) => (
          <path key={d.slice(0, 24)} d={d} />
        ))}
      </g>
    </svg>
  );
}

/**
 * CoreValley's logo, its mark and lettering (the official artwork, in its own colours), as one image named
 * "CoreValley": the maker's credit beside the product. `height` is the mark's height.
 */
export function CoreValleyLogo({ height = 16 }) {
  return (
    <span
      role="img"
      aria-label="CoreValley"
      style={{ display: 'inline-flex', alignItems: 'center', gap: Math.round(height * 0.2), color: 'inherit' }}
    >
      <Brandmark size={height} />
      <Wordmark height={Math.round(height * 0.56)} />
    </span>
  );
}
