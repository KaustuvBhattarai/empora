/**
 * Which forms on screen hold unsaved changes (UX-014). Each form registers while it is dirty (components/form.jsx
 * UnsavedChangesGuard); the one prompt in the frame (UnsavedChangesPrompt, in Layout) asks before leaving when any
 * form is dirty. One registry instead of a router blocker per form: React Router consults only one blocker at a time,
 * and a page can hold several forms (Settings, a drawer over a page).
 */

const dirty = new Map(); // form id -> what is unsaved
const listeners = new Set();
let version = 0;

function changed() {
  version += 1;
  for (const fn of listeners) fn();
}

export function markDirty(id, message) {
  if (dirty.get(id) === message) return;
  dirty.set(id, message);
  changed();
}

export function markClean(id) {
  if (dirty.delete(id)) changed();
}

export const anyDirty = () => dirty.size > 0;

/** What the prompt says: the message of the form registered last (the one most likely in front). */
export function unsavedMessage() {
  const all = [...dirty.values()];
  return all[all.length - 1] ?? '';
}

export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export const snapshot = () => version;

/**
 * The layer of the app-wide questions ("Leave without saving?", "Are you still there?"). They are mounted once in the
 * frame, before any page opens a drawer or dialog, so on Mantine's shared dialog layer (200) an open drawer would
 * cover them. Above dialogs and their menus (300), below notifications (400).
 */
export const FRONT_DIALOG_Z = 350;

/** Leaving `from` for `to` loses work: a different page (not just other filters), and not the sign-in page. */
export function leaving(from, to) {
  return anyDirty() && from.pathname !== to.pathname && to.pathname !== '/login';
}
