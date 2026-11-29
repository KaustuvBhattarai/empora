import { Modal } from '@mantine/core';

/**
 * Detail and form windows open centred on the page, like Add employee: one window style for every record, form and
 * editor. It takes the props the side drawers took (opened, onClose, title, size, padding, styles, classNames...), so
 * a page swaps `Drawer` from Mantine for this one and nothing else changes. Drawer sizes become widths a little wider
 * than the drawer was, since a centred window has room on both sides; `position` and `offset` no longer apply.
 */
const WIDTH = { xs: 440, sm: 520, md: 600, lg: 760, xl: 920 };

export function Drawer({ position: _position, offset: _offset, size = 'md', classNames, ...rest }) {
  const px = typeof size === 'number' ? Math.max(size, WIDTH.xs) : WIDTH[size];
  return (
    <Modal
      centered
      size={px ? `min(${px}px, 94vw)` : size}
      classNames={{ ...classNames, header: ['hj-modal-head-centred', classNames?.header].filter(Boolean).join(' ') }}
      {...rest}
    />
  );
}
