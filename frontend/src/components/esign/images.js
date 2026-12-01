/**
 * Pictures for documents written in Empora, made small in the browser before they are sent: the server takes PNG,
 * JPEG or GIF data URLs only (at most 1.5 MB each), so anything else (an SVG logo, a WebP) is redrawn as a PNG.
 */

/** The most one picture in the text may weigh, as bytes (the server's limit). */
export const PICTURE_MAX_BYTES = 1_500_000;

/** A File or Blob as a data URL. */
export function readDataUrl(file) {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result));
    r.onerror = () => reject(new Error('The picture could not be read.'));
    r.readAsDataURL(file);
  });
}

function loadImage(src) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error('The picture could not be opened. Use a PNG or JPEG.'));
    img.src = src;
  });
}

/** Bytes of a base64 data URL. */
export const dataUrlBytes = (url) => Math.floor(((url.length - url.indexOf(',') - 1) * 3) / 4);

function draw(img, width) {
  const w0 = img.naturalWidth || img.width || width;
  const h0 = img.naturalHeight || img.height || width;
  const w = Math.max(1, Math.round(Math.min(width, w0)));
  const h = Math.max(1, Math.round((h0 * w) / w0));
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  c.getContext('2d').drawImage(img, 0, 0, w, h);
  return c;
}

/**
 * A picture for the text: at most `maxWidth` pixels wide and `maxBytes` heavy. A PNG stays a PNG while it fits
 * (keeps transparency, e.g. a stamp), otherwise it becomes a JPEG, made smaller until it fits.
 * Answers {src, width} (width in pixels, for the style).
 */
export async function pictureFromFile(file, { maxWidth = 1600, maxBytes = PICTURE_MAX_BYTES } = {}) {
  const img = await loadImage(await readDataUrl(file));
  let width = Math.min(maxWidth, img.naturalWidth || maxWidth);
  for (let tries = 0; tries < 6; tries += 1) {
    const c = draw(img, width);
    if (file.type === 'image/png') {
      const png = c.toDataURL('image/png');
      if (dataUrlBytes(png) <= maxBytes) return { src: png, width: c.width };
    }
    for (const q of [0.88, 0.75, 0.6]) {
      const jpg = c.toDataURL('image/jpeg', q);
      if (dataUrlBytes(jpg) <= maxBytes) return { src: jpg, width: c.width };
    }
    width = Math.round(width * 0.75);
  }
  throw new Error('The picture is too large. Use a smaller one.');
}

/** Any picture (an SVG or WebP logo too) as a PNG data URL at most `maxWidth` wide; null when it cannot be drawn. */
export async function pngDataUrl(src, maxWidth = 600) {
  if (!src) return null;
  try {
    const img = await loadImage(src);
    // An SVG without a size of its own draws at 0×0: give it the width wanted.
    const c = draw(img, img.naturalWidth ? maxWidth : maxWidth);
    return c.toDataURL('image/png');
  } catch {
    return null;
  }
}
