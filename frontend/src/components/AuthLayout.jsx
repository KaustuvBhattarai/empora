import { PasswordInput, Text, TextInput, Title, Tooltip } from '@mantine/core';
import { useEffect } from 'react';
import { fmtDateLong, todayNpt } from '../lib/format';
import { useLook } from './AppearanceProvider';
import { Brand, Brandmark } from './Brand';
import { LOOKS } from './looks';
import { SkyScene, useSky } from './sky/SkyScene';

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
 * The frame of the screens before the app (sign in, two-step, a forced password change): the sky over Nepal at this
 * hour (components/sky), the product lockup, and one card of glass. It names the product (Hajiri, by CoreValley) and
 * nothing about the company or the server (BRIEF §4.6). `title` sets the browser tab title; `below` sits under the
 * card (a way back).
 */
export function AuthLayout({ title, children, width = 420, below }) {
  const scene = useSky();
  useEffect(() => {
    document.title = title ? `${title} · Hajiri` : 'Hajiri';
  }, [title]);
  return (
    <main className="hj-auth" data-phase={scene.phase}>
      <SkyScene scene={scene} />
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
        <span>Hajiri, by CoreValley</span>
        <span>{fmtDateLong(todayNpt())}</span>
      </footer>
    </main>
  );
}

/**
 * The top of an auth card: the CoreValley mark on a small tile of glass, the screen's title and one line under it.
 * `icon` replaces the mark (a lock for a password change, for example).
 */
export function AuthHeading({ title, children, icon }) {
  return (
    <div className="hj-auth-heading">
      <div className="hj-auth-tile" aria-hidden>
        {icon ?? <Brandmark size={26} />}
      </div>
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
