/*
 * The arithmetic of swiping a request card on a phone: right asks to approve, left asks to reject. A swipe never
 * decides by itself; the page asks to confirm first. No React here, so it is tested in Node.
 */

/** How far a finger moves before the gesture counts as a swipe or a scroll. */
export const SLOP = 10;

/** 'x' once a touch is clearly sideways, 'y' once it is a scroll, null while it is still too short to tell. */
export function axisOf(dx, dy, slop = SLOP) {
  const x = Math.abs(dx);
  const y = Math.abs(dy);
  if (x < slop && y < slop) return null;
  return x > y * 1.2 ? 'x' : 'y';
}

/** The distance that arms a swipe: about a third of the card, never under 88 px nor over 140 px. */
export function threshold(width) {
  return Math.round(Math.min(140, Math.max(88, (Number(width) || 0) * 0.35)));
}

/** Where the card is drawn for a finger `dx` away: with the finger up to the threshold, then a firmer pull. */
export function follow(dx, limit) {
  const a = Math.abs(dx);
  if (a <= limit) return dx;
  return Math.sign(dx) * (limit + (a - limit) * 0.3);
}

/** What a swipe released at `dx` asks for: 'approve' (right), 'reject' (left) or null (not far enough). */
export function swipeDecision(dx, width) {
  const t = threshold(width);
  if (dx >= t) return 'approve';
  if (dx <= -t) return 'reject';
  return null;
}
