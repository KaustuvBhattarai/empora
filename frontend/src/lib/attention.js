import { withFilters } from './useUrlFilters';

/**
 * Where each Overview "Needs attention" item is dealt with (empora/dashboard/services.py `needsAttention` kinds).
 * Every kind the server sends has its page here. A kind this list does not know yet gets no link: the item still
 * shows its text, and nobody is sent back to the page they are on (audit 03 §4).
 */
export const ATTENTION_TARGETS = {
  device_offline: { to: '/settings/devices', action: 'Check the terminal' },
  unmapped_punches: { to: withFilters('/settings/devices', { tab: 'unmapped' }), action: 'Map the PINs' },
  ot_unapproved: { to: '/attendance/overtime', action: 'Review overtime' },
  leave_overdue: { to: withFilters('/approvals', { kind: 'leave_request' }), action: 'Open leave approvals' },
};

/** The page that deals with an attention item, or null when there is none to link to. */
export function attentionTarget(kind) {
  return ATTENTION_TARGETS[kind] ?? null;
}
