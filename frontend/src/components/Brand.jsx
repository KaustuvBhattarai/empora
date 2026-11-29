import { useId } from 'react';
import { BRANDMARK, EMPORA_ICON, EMPORA_WORDMARK, WORDMARK } from './brandPaths';

/** An id for the gradients of one drawing: two logos on a page must not share them. */
function useDrawingId(prefix) {
  return `${prefix}-${useId().replace(/[^a-zA-Z0-9-]/g, '')}`;
}

/**
 * The Empora app icon: a solid capital E, cut once at 45° between its top arm and the rest, white on a black tile. It
 * keeps its own colours in every look, as an app icon does. Below 48 px the E is drawn larger, on a grid that puts its
 * edges on whole pixels at 16 and 32 px, so it stays sharp in the toolbar and the sidebar; there it is exactly as tall
 * as the capitals of the word beside it in the lockup. Decorative unless given a `title`.
 */
export function EmporaIcon({ size = 24, title, style }) {
  const id = useDrawingId('empora');
  const { viewBox, tile, e, eSmall, colors: c } = EMPORA_ICON;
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
      </defs>
      <path d={tile} fill={`url(#${id}-bg)`} />
      <path d={size >= 48 ? e : eSmall} fill={c.ink} />
    </svg>
  );
}

/** The word EMPORA in the text colour (Michroma capitals, drawn as outlines). `cap` is their height in px. */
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
 * on it. `height` is the icon's height; `wordmark={false}` leaves the word out, and `icon={false}` the icon (the word
 * alone, as in the sidebar and at the top of the sign-in screens). The lockup is an image named "Empora"; inside a
 * link, give the link its own name ("Empora home") and pass `decorative`. CoreValley, which makes Empora, is credited
 * where the product introduces itself (the sign-in screens), with its own logo (`CoreValleyLogo`).
 */
export function Brand({ height = 22, icon = true, wordmark = true, decorative = false }) {
  return (
    <span
      role={decorative ? undefined : 'img'}
      aria-label={decorative ? undefined : 'Empora'}
      aria-hidden={decorative ? true : undefined}
      style={{ display: 'inline-flex', alignItems: 'center', gap: Math.round(height * 0.36), color: 'inherit' }}
    >
      {icon ? <EmporaIcon size={height} /> : null}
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
