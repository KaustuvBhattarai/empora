import { PasswordInput, Text, TextInput, Title, Tooltip } from '@mantine/core';
import { useEffect, useRef, useState } from 'react';
import pictures from '../assets/signin/index.json';
import { fmtDateLong, todayNpt } from '../lib/format';
import { useLook, useShownLook } from './AppearanceProvider';
import { Brand, CoreValleyLogo, EmporaIcon } from './Brand';
import { LOOKS } from './looks';

/** The prepared files of the sign-in pictures, by path (scripts/signin-backgrounds.py writes them). */
const FILES = import.meta.glob('../assets/signin/*.{avif,webp}', { eager: true, query: '?url', import: 'default' });

/** Every width one picture was prepared in, as a `srcset`. */
function srcSet(look, format) {
  return pictures[look].widths.map((w) => `${FILES[`../assets/signin/${look}-${w}.${format}`]} ${w}w`).join(', ');
}

/** Light, dark, pitch black or the device's setting, as four small buttons in one glass capsule. */
export function SchemeSwitch() {
  const [look, setLook] = useLook();
  return (
    <div className="hj-look" role="group" aria-label="Look">
      {LOOKS.map((s) => (
        <Tooltip key={s.value} label={s.label} openDelay={350}>
          <button type="button" aria-pressed={look === s.value} aria-label={s.label} onClick={() => setLook(s.value)}>
            <s.icon size={15} stroke={1.8} aria-hidden />
          </button>
        </Tooltip>
      ))}
    </div>
  );
}

/**
 * The picture behind the sign-in screens: one for each look (light, dark, pitch black). It covers the screen and fades
 * in over its own average colour once it has loaded, so the form never waits for it. The browser picks the file: AVIF
 * where it can, and a width for the screen (a phone gets the smallest, since the card covers most of the picture).
 * Decorative: hidden from assistive technology and never in the way of a click.
 */
function AuthBackdrop({ look }) {
  const [loaded, setLoaded] = useState(null);
  const img = useRef(null);
  // A picture already in the cache can finish before its load handler is attached.
  useEffect(() => {
    if (img.current?.complete && img.current.naturalWidth) setLoaded(look);
  }, [look]);
  const picture = pictures[look];
  const largest = picture.widths[picture.widths.length - 1];
  // The picture covers the screen: it is as wide as the screen, or as wide as the screen's height makes it.
  // On a phone the card covers most of it, so a phone is told a width that picks the smallest file at any density.
  const sizes = `(max-width: 30em) 426px, max(100vw, ${Math.round(picture.aspect * 100)}vh)`;
  return (
    <div className="hj-auth-backdrop" style={{ backgroundColor: picture.color }} aria-hidden>
      <picture key={look}>
        <source type="image/avif" srcSet={srcSet(look, 'avif')} sizes={sizes} />
        <img
          ref={img}
          src={FILES[`../assets/signin/${look}-${largest}.webp`]}
          srcSet={srcSet(look, 'webp')}
          sizes={sizes}
          alt=""
          decoding="async"
          fetchPriority="high"
          data-loaded={loaded === look || undefined}
          onLoad={() => setLoaded(look)}
        />
      </picture>
    </div>
  );
}

/**
 * The frame of the screens before the app (sign in, two-step, a forced password change): a picture for the look in
 * use, the product lockup, and one card of glass. It names the product (Empora, by CoreValley) and nothing about the
 * company or the server (BRIEF §4.6). `title` sets the browser tab title; `below` sits under the card (a way back).
 */
export function AuthLayout({ title, children, width = 420, below }) {
  const look = useShownLook();
  useEffect(() => {
    document.title = title ? `${title} · Empora` : 'Empora';
  }, [title]);
  return (
    <main className="hj-auth">
      <AuthBackdrop look={look} />
      <header className="hj-auth-top">
        <Brand height={26} />
        <SchemeSwitch />
      </header>
      <div className="hj-auth-stage">
        <div className="hj-auth-card" style={{ maxWidth: width }}>
          {children}
        </div>
        {below ? <div className="hj-auth-below">{below}</div> : null}
      </div>
      <footer className="hj-auth-foot">
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          Empora, by <CoreValleyLogo height={16} />
        </span>
        <span>{fmtDateLong(todayNpt())}</span>
      </footer>
    </main>
  );
}

/** The app icon over the sign-in title: it rests on the card with a soft shadow, as an installed icon does. */
const ICON_STYLE = {
  marginBottom: 18,
  filter: 'drop-shadow(0 10px 12px rgba(23, 50, 92, 0.26)) drop-shadow(0 2px 3px rgba(23, 50, 92, 0.14))',
};

/**
 * The top of an auth card: the Empora app icon, the screen's title and one line under it. `icon` puts a symbol on a
 * small tile of glass in the icon's place (a lock for a password change, for example).
 */
export function AuthHeading({ title, children, icon }) {
  return (
    <div className="hj-auth-heading">
      {icon ? (
        <div className="hj-auth-tile" aria-hidden>
          {icon}
        </div>
      ) : (
        <EmporaIcon size={60} style={ICON_STYLE} />
      )}
      <Title order={1}>{title}</Title>
      {children ? (
        <Text className="hj-auth-lead" size="sm">
          {children}
        </Text>
      ) : null}
    </div>
  );
}

/**
 * A field of the auth card: a tall filled field with an icon, whose label rests inside it and moves up when the field
 * has focus or a value (styles.css, .hj-auth-field). The label stays a real label, so it is read out and clickable.
 */
export function AuthField({ icon, password = false, ...props }) {
  const Field = password ? PasswordInput : TextInput;
  return (
    <Field
      {...props}
      // One space: the label, not a placeholder, says what the field is; ":placeholder-shown" tells empty from filled.
      placeholder=" "
      leftSection={icon}
      leftSectionPointerEvents="none"
      classNames={{ root: 'hj-auth-field', ...(props.classNames ?? {}) }}
      inputWrapperOrder={['label', 'input', 'description', 'error']}
    />
  );
}
