/**
 * The passport photo crop: a 35 x 45 frame over the photo, which the person moves and zooms. The photo first covers
 * the frame (`cover`), then `zoom` (1 or more) enlarges it and `x`, `y` (screen pixels) move it; it never leaves a gap
 * in the frame. The server takes photos of at least 350 x 450 pixels.
 */

export const RATIO = 35 / 45;
export const MIN_SIZE = { width: 350, height: 450 };
const OUT_MAX_WIDTH = 900;

/** The photo's scale on screen when it just covers the frame. */
export const coverScale = (img, frame) => Math.max(frame.width / img.width, frame.height / img.height);

/** Keep the offsets inside what the zoomed photo allows, so it always fills the frame. */
export function clampOffset(img, frame, zoom, x, y) {
  const s = coverScale(img, frame) * zoom;
  const maxX = Math.max(0, (img.width * s - frame.width) / 2);
  const maxY = Math.max(0, (img.height * s - frame.height) / 2);
  return { x: Math.min(maxX, Math.max(-maxX, x)), y: Math.min(maxY, Math.max(-maxY, y)) };
}

/** The part of the photo inside the frame, in the photo's own pixels. */
export function cropRect(img, frame, zoom, x, y) {
  const s = coverScale(img, frame) * zoom;
  const sw = frame.width / s;
  const sh = frame.height / s;
  return { sx: (img.width - sw) / 2 - x / s, sy: (img.height - sh) / 2 - y / s, sw, sh };
}

/** The size to save the crop at: its own pixels up to 900 wide, never enlarged (the server checks the minimum). */
export function outputSize(rect) {
  const width = Math.min(OUT_MAX_WIDTH, Math.floor(rect.sw));
  return { width, height: Math.round(width / RATIO) };
}

/** Is the crop sharp enough for the server's minimum? */
export const bigEnough = (rect) => rect.sw >= MIN_SIZE.width - 0.5 && rect.sh >= MIN_SIZE.height - 0.5;
