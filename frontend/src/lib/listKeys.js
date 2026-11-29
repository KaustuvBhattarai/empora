/**
 * Keyboard paths for lists (UX-016: finding an employee from the list took 26 key presses). "/" jumps to the page's
 * list search (the field marked `data-list-search`); ArrowDown from there moves to the first row that opens a record,
 * and ArrowUp and ArrowDown then go row to row (components/DataTable.jsx). A key typed into a field, a key with Ctrl,
 * Alt or Cmd, and any key while a dialog is open are left alone.
 *
 * Installed once in main.jsx.
 */

const EDITABLE =
  'input, textarea, select, [contenteditable=""], [contenteditable="true"], [role="textbox"], [role="combobox"], [role="spinbutton"]';
export const LIST_SEARCH = 'main [data-list-search]';
export const LIST_ROWS = 'main [data-clickable]';

/** Whether a key pressed on this element is someone typing (so it must not act as a shortcut). */
export function isTyping(el) {
  return typeof Element !== 'undefined' && el instanceof Element && !!el.closest(EDITABLE);
}

/** What a key should do, or null (pure; unit-tested). */
export function listKeyAction(e, { dialogOpen = false } = {}) {
  if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || dialogOpen) return null;
  if (e.key === '/' && !e.typing) return 'focus-search';
  if (e.key === 'ArrowDown' && e.inSearch) return 'first-row';
  return null;
}

let installed = false;

export function installListKeys() {
  if (installed || typeof document === 'undefined') return;
  installed = true;
  document.addEventListener('keydown', (e) => {
    const t = e.target;
    const action = listKeyAction(
      {
        key: e.key,
        ctrlKey: e.ctrlKey,
        metaKey: e.metaKey,
        altKey: e.altKey,
        defaultPrevented: e.defaultPrevented,
        typing: isTyping(t),
        inSearch: t instanceof Element && t.matches('[data-list-search]'),
      },
      { dialogOpen: !!document.querySelector('[role="dialog"][aria-modal="true"]') },
    );
    if (action === 'focus-search') {
      const search = document.querySelector(LIST_SEARCH);
      if (!(search instanceof HTMLElement)) return;
      e.preventDefault();
      search.focus();
      if (search instanceof HTMLInputElement) search.select();
    } else if (action === 'first-row') {
      const first = document.querySelector(LIST_ROWS);
      if (!(first instanceof HTMLElement)) return;
      e.preventDefault();
      first.focus();
    }
  });
}
