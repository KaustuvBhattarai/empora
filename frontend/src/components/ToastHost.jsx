import { Notifications } from '@mantine/notifications';
import { useMediaQuery } from '@mantine/hooks';
import { PHONE } from '../lib/media';

/** Toasts: bottom right on a desktop; at the top on phones, below the safe area, so they never cover the tab bar or buttons. */
export function ToastHost() {
  const phone = useMediaQuery(PHONE, false, { getInitialValueInEffect: false });
  return <Notifications position={phone ? 'top-center' : 'bottom-right'} />;
}
