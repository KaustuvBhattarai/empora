import { IconDeviceDesktop, IconMoon, IconMoonFilled, IconSun } from '@tabler/icons-react';

/** The four looks a person switches between (components/AppearanceProvider useLook). */
export const LOOKS = [
  { value: 'light', label: 'Light', icon: IconSun },
  { value: 'dark', label: 'Dark', icon: IconMoon },
  { value: 'black', label: 'Pitch black', icon: IconMoonFilled },
  { value: 'auto', label: 'Match my device', icon: IconDeviceDesktop },
];
