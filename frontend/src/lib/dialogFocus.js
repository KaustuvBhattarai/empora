/**
 * Where focus lands when a dialog opens (UX-003). Mantine focuses a dialog's first focusable element, which is the
 * close button in its header, so a screen reader announced only "Close" and the person had to Tab past it to start.
 * This moves that first focus to the first field of the dialog's body, or, in a dialog without fields, to its title, as
 * the Reject dialog already did by hand. A dialog that names its own first focus (`data-autofocus`) is left alone, and
 * so is the close button when someone reaches it with Tab from inside the dialog.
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

let installed = false;

export function installDialogFocus() {
  if (installed || typeof document === 'undefined') return;
  installed = true;
  document.addEventListener(
    'focusin',
    (e) => {
      const target = e.target;
      if (!(target instanceof HTMLElement) || !target.matches(CLOSE)) return;
      const dialog = target.closest('[role="dialog"]');
      if (!dialog || dialog.dataset.hjFirstFocus) return;
      dialog.dataset.hjFirstFocus = '1';
      // Focus came from inside the dialog: the person chose the close button.
      if (e.relatedTarget instanceof Node && dialog.contains(e.relatedTarget)) return;
      if (dialog.querySelector('[data-autofocus]')) return;
      const to = initialFocusOf(dialog);
      if (to && to !== target) to.focus({ preventScroll: true });
    },
    true,
  );
}
