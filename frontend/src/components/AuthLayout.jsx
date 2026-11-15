import { Center, SegmentedControl, Text, useMantineColorScheme, VisuallyHidden } from '@mantine/core';
import { IconDeviceDesktop, IconMoon, IconSun } from '@tabler/icons-react';
import { useEffect } from 'react';
import { Brand } from './Brand';

const SCHEMES = [
  { value: 'light', label: 'Light', icon: IconSun },
  { value: 'dark', label: 'Dark', icon: IconMoon },
  { value: 'auto', label: 'Match my device', icon: IconDeviceDesktop },
];

/** Light, dark or the device's setting, as three small icon buttons with names for screen readers. */
export function SchemeSwitch() {
  const { colorScheme, setColorScheme } = useMantineColorScheme();
  return (
    <SegmentedControl
      size="xs"
      radius="md"
      value={colorScheme}
      onChange={setColorScheme}
      aria-label="Colour scheme"
      data={SCHEMES.map((s) => ({
        value: s.value,
        label: (
          <Center style={{ gap: 6 }}>
            <s.icon size={14} stroke={1.8} aria-hidden />
            <VisuallyHidden>{s.label}</VisuallyHidden>
          </Center>
        ),
      }))}
    />
  );
}

/**
 * The frame of the screens before the app (sign in, two-step, a forced password change): the product lockup, one
 * card, and a quiet footer. It names the product (Hajiri, by CoreValley) and nothing about the company or the server
 * (BRIEF §4.6). `title` sets the browser tab title.
 */
export function AuthLayout({ title, children, width = 400, below }) {
  useEffect(() => {
    document.title = title ? `${title} · Hajiri` : 'Hajiri';
  }, [title]);
  return (
    <main className="hj-auth">
      <div style={{ marginBottom: 28 }}>
        <Brand height={26} />
      </div>
      <div className="hj-auth-card" style={{ maxWidth: width }}>
        {children}
      </div>
      {below ? <div style={{ marginTop: 16, textAlign: 'center' }}>{below}</div> : null}
      <footer
        style={{
          marginTop: 'auto',
          paddingTop: 32,
          display: 'flex',
          alignItems: 'center',
          gap: 16,
          flexWrap: 'wrap',
          justifyContent: 'center',
        }}
      >
        <Text size="xs" c="dimmed">
          Hajiri, by CoreValley
        </Text>
        <SchemeSwitch />
      </footer>
    </main>
  );
}
