import { Text } from '@mantine/core';

/**
 * A name in Nepali (an employee's or a company's `nameNe`). It is marked `lang="ne"`, so screen readers pronounce it
 * as Nepali and the browser picks the Devanagari font (Noto Sans Devanagari, loaded only when such text is shown).
 * Renders nothing when there is no Nepali name. Rendering only: the Nepali interface itself is a separate module.
 */
export function NepaliName({ children, size = 'xs', c = 'dimmed', ...rest }) {
  if (!children) return null;
  return (
    <Text component="span" lang="ne" className="hj-ne" size={size} c={c} {...rest}>
      {children}
    </Text>
  );
}
