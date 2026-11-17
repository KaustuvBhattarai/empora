import { useId } from 'react';
import { BRANDMARK, WORDMARK } from './brandPaths';

/** The CoreValley brand mark (cloud and valley) in its fixed green gradient. Decorative unless given a `title`. */
export function Brandmark({ size = 24, title }) {
  const id = `cvmark-${useId().replace(/[^a-zA-Z0-9-]/g, '')}`;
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
 * The product lockup: CoreValley's mark and lettering (the official artwork, in its own colours), then the product
 * name in the app's typeface. CoreValley makes Hajiri; the employer using it is never named here. `height` is the
 * mark's height; `product={false}` leaves the product name out; `wordmark={false}` leaves the lettering out (tight
 * places such as a phone toolbar). The lockup is an image named "CoreValley Hajiri"; inside a link, give the link its
 * own name and pass `decorative`.
 */
export function Brand({ height = 22, product = true, wordmark = true, decorative = false }) {
  const label = product ? 'CoreValley Hajiri' : 'CoreValley';
  return (
    <span
      role={decorative ? undefined : 'img'}
      aria-label={decorative ? undefined : label}
      aria-hidden={decorative ? true : undefined}
      style={{ display: 'inline-flex', alignItems: 'center', gap: Math.round(height * 0.36), color: 'inherit' }}
    >
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: Math.round(height * 0.2) }}>
        <Brandmark size={height} />
        {wordmark ? <Wordmark height={Math.round(height * 0.56)} /> : null}
      </span>
      {product ? (
        <span
          style={{
            fontFamily: '"JetBrains Mono Variable", "JetBrains Mono", ui-monospace, monospace',
            fontSize: Math.max(13, Math.round(height * 0.62)),
            fontWeight: 100,
            textTransform: 'uppercase',
            letterSpacing: '0.16em',
            color: 'inherit',
            paddingLeft: wordmark ? Math.round(height * 0.36) : 0,
            paddingRight: '0.16em',
            borderLeft: wordmark ? '1px solid color-mix(in srgb, currentColor 28%, transparent)' : 0,
            lineHeight: 1.2,
          }}
        >
          Hajiri
        </span>
      ) : null}
    </span>
  );
}
