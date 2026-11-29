/**
 * Where focus lands when a dialog opens (UX-003). Mantine focuses a dialog's first focusable element, which is the
 * close button in its header, so a screen reader announced only "Close" and the person had to Tab past it to start.
 * This moves that first focus to the first field of the dialog's body, or, in a dialog without fields, to its title, as
 * the Reject dialog already did by hand. A dialog that names its own first focus (`data-autofocus`) is left alone, and
 * so is the close button when someone reaches it with Tab or a click.
 *
 * Installed once in main.jsx; every Mantine Modal and Drawer of the app goes through it, without changes to the 200
 * places that open one.
 */

const CLOSE = '.mantine-Modal-close, .mantine-Drawer-close';
const FIELD = 'input:not([type="hidden"]), textarea, select';

function reachable(el) {
  if (el.disabled || el.closest('[hidden], [aria-hidden="true"], fieldset[disabled]')) return false;
  if (el.tabIndex < 0) return false;
  const box = el.getBoundingClientRect();
  return box.width > 0 || box.height > 0;
}

/** The element a newly opened dialog should focus: its first field, else its title (made focusable), else nothing. */
export function initialFocusOf(dialog) {
  const body = dialog.querySelector('.mantine-Modal-body, .mantine-Drawer-body') ?? dialog;
  const field = Array.from(body.querySelectorAll(FIELD)).find(reachable);
  if (field) return field;
  if (dialog.matches('.mantine-Drawer-content, .mantine-Drawer-root *')) return null;
  const title = dialog.querySelector('.mantine-Modal-title');
  if (title && !title.hasAttribute('tabindex')) title.setAttribute('tabindex', '-1');
  return title;
}

/** How long after a dialog opens a focus jump to its close button is taken as the library's, not the person's. */
export const SETTLE_MS = 1500;
/** A Tab press or a pointer press this recent means the person moved focus themselves. */
export const USER_MOVE_MS = 150;

/**
 * Whether focus that just landed on a dialog's close button should move to the dialog's first field (pure; tested).
 * Mantine can focus the close button more than once while a dialog opens (its focus trap runs again when the content
 * renders), so the first jump is not the only one; but once the person presses Tab or clicks, their choice stands.
 */
export function shouldRedirect({ now, openedAt, lastUserMove, hasAutofocus }) {
  if (hasAutofocus) return false;
  // A Tab or click inside the open dialog (the click that opened it came before, so it does not count).
  if (lastUserMove >= openedAt && now - lastUserMove < USER_MOVE_MS) return false;
  return now - openedAt <= SETTLE_MS;
}

let installed = false;
let lastUserMove = -Infinity;

export function installDialogFocus() {
  if (installed || typeof document === 'undefined') return;
  installed = true;
  const userMoved = () => {
    lastUserMove = performance.now();
  };
  document.addEventListener('keydown', (e) => e.key === 'Tab' && userMoved(), true);
  document.addEventListener('pointerdown', userMoved, true);
  document.addEventListener(
    'focusin',
    (e) => {
      const target = e.target;
      if (!(target instanceof HTMLElement) || !target.matches(CLOSE)) return;
      const dialog = target.closest('[role="dialog"]');
      if (!dialog) return;
      const now = performance.now();
      if (!dialog.dataset.hjOpenedAt) dialog.dataset.hjOpenedAt = String(now);
      const go = shouldRedirect({
        now,
        openedAt: Number(dialog.dataset.hjOpenedAt),
        lastUserMove,
        hasAutofocus: !!dialog.querySelector('[data-autofocus]'),
      });
      if (!go) return;
      const to = initialFocusOf(dialog);
      if (to && to !== target) to.focus({ preventScroll: true });
    },
    true,
  );
}
