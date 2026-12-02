/**
 * Export of the org chart as a standalone SVG (cards, connector lines, group frames and a title), and its rasterising to
 * PNG in the browser. The SVG uses only the colours passed in (the caller resolves them from the theme), embeds avatars
 * only as data: image URLs (so a canvas drawing it is never tainted) and XML-escapes every piece of text.
 */

import { fmt } from './connectors';

const FONT = "'Inter Variable', Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif";
const PAD = 48;
const HEADER = 72;

const FALLBACK = {
  canvas: 'white',
  surface: 'white',
  line: 'lightgray',
  lineStrong: 'darkgray',
  text: 'black',
  text2: 'dimgray',
  muted: 'gray',
  accent: 'royalblue',
};

/** Text made safe for XML: the five special characters escaped, characters XML does not allow dropped. */
export function xmlEscape(value) {
  let out = '';
  for (const ch of String(value ?? '')) {
    const c = ch.codePointAt(0);
    const allowed = c === 9 || c === 10 || c === 13 || (c >= 32 && c < 0xd800) || (c > 0xdfff && c < 0xfffe) || c > 0xffff;
    if (!allowed) continue;
    if (ch === '&') out += '&amp;';
    else if (ch === '<') out += '&lt;';
    else if (ch === '>') out += '&gt;';
    else if (ch === '"') out += '&quot;';
    else if (ch === "'") out += '&apos;';
    else out += ch;
  }
  return out;
}

/** Up to two initials from a name ("Sita Sharma" -> "SS"), or "?". */
export function initials(name) {
  const words = String(name ?? '')
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (!words.length) return '?';
  const first = Array.from(words[0])[0] ?? '';
  const last = words.length > 1 ? (Array.from(words[words.length - 1])[0] ?? '') : '';
  return (first + last).toUpperCase() || '?';
}

/** Cut text to about `width` px at `size` px (average glyph width `factor` em), ending in an ellipsis when cut. */
function fitText(text, width, size, factor) {
  const chars = Array.from(String(text ?? ''));
  const max = Math.max(1, Math.floor(width / (size * factor)));
  return chars.length <= max ? chars.join('') : `${chars.slice(0, Math.max(1, max - 1)).join('')}…`;
}

const attrs = (o) =>
  Object.entries(o)
    .filter(([, v]) => v !== undefined && v !== null && v !== false)
    .map(([k, v]) => ` ${k}="${typeof v === 'number' ? fmt(v) : xmlEscape(v)}"`)
    .join('');
const el = (name, o, body) => (body === undefined ? `<${name}${attrs(o)}/>` : `<${name}${attrs(o)}>${body}</${name}>`);

function tagsOf(node) {
  const tags = [];
  if (node.is_head || node.head_of) {
    const head = node.head_acting ? 'Acting head' : 'Head';
    tags.push(node.head_of ? `${head} · ${node.head_of}` : head);
  }
  const t = node.temp_assignment;
  if (t && typeof t === 'object') {
    const kind = t.kind === 'deputation' ? 'Deputation' : 'Acting';
    const label = t.label ?? node.designation;
    tags.push(label ? `${kind} · ${label}` : kind);
  }
  return tags.join('   ');
}

/** Lines of text stacked and centred in a card: [{ text, size, weight, fill, factor, spacing? }]. */
function textBlock(lines, x, cardY, cardH, width) {
  const shown = lines.filter((l) => l.text);
  const lh = (l) => Math.round(l.size * 1.4);
  const total = shown.reduce((s, l) => s + lh(l), 0);
  let y = cardY + (cardH - total) / 2;
  let out = '';
  for (const l of shown) {
    const baseline = y + lh(l) * 0.74;
    out += el(
      'text',
      {
        x,
        y: baseline,
        'font-size': l.size,
        'font-weight': l.weight,
        fill: l.fill,
        'letter-spacing': l.spacing,
      },
      xmlEscape(fitText(l.text, width, l.size, l.factor)),
    );
    y += lh(l);
  }
  return out;
}

/**
 * @param {{ layout: object, paths: Array<{ parent, d }>, byId: Map, openRoles?: Array<object>, colors: object,
 *   avatars?: Map<string, string>, title?: string }} args
 * @returns {string} a standalone SVG document.
 */
export function buildSvg({ layout, paths = [], byId = new Map(), openRoles = [], colors = {}, avatars = new Map(), title }) {
  const c = { ...FALLBACK };
  for (const [k, v] of Object.entries(colors ?? {})) if (v) c[k] = v;
  const bounds = layout?.bounds ?? { x: 0, y: 0, w: 0, h: 0 };
  const header = title ? HEADER : 0;
  const vb = { x: bounds.x - PAD, y: bounds.y - PAD - header, w: bounds.w + 2 * PAD, h: bounds.h + 2 * PAD + header };
  const roles = new Map((openRoles ?? []).filter(Boolean).map((r) => [`role:${r.id}`, r]));

  const defs = [];
  const parts = [];
  parts.push(el('rect', { x: vb.x, y: vb.y, width: vb.w, height: vb.h, fill: c.canvas }));
  if (title) {
    parts.push(
      el(
        'text',
        { x: vb.x + PAD, y: vb.y + PAD + 22, 'font-size': 24, 'font-weight': 600, fill: c.text, 'letter-spacing': '0.01em' },
        xmlEscape(fitText(title, Math.max(200, vb.w - 2 * PAD), 24, 0.56)),
      ),
    );
  }

  for (const g of layout?.groups ?? []) {
    parts.push(
      el(
        'g',
        { class: 'group', 'data-group': g.id },
        el('rect', { x: g.x, y: g.y, width: g.w, height: g.h, rx: 20, fill: 'none', stroke: c.line, 'stroke-dasharray': '4 6' }) +
          el('text', { x: g.x + 24, y: g.y + 28, 'font-size': 13, 'font-weight': 600, fill: c.text2 }, xmlEscape(g.label)),
      ),
    );
  }

  if (paths.length) {
    const lines = paths.map((p) => el('path', { d: p.d, 'data-parent': p.parent }));
    parts.push(
      el(
        'g',
        {
          class: 'connectors',
          fill: 'none',
          stroke: c.lineStrong,
          'stroke-width': 1.5,
          'stroke-linecap': 'round',
          'stroke-linejoin': 'round',
        },
        lines.join(''),
      ),
    );
  }

  let clip = 0;
  for (const [key, b] of layout?.boxes ?? []) {
    const body = [];
    if (b.kind === 'role') {
      const r = roles.get(key) ?? {};
      body.push(
        el('rect', { x: b.x, y: b.y, width: b.w, height: b.h, rx: 16, fill: c.canvas, stroke: c.muted, 'stroke-dasharray': '6 5' }),
      );
      const size = 44;
      const ax = b.x + 16;
      const cy = b.y + b.h / 2;
      body.push(el('circle', { cx: ax + size / 2, cy, r: size / 2 - 0.5, fill: 'none', stroke: c.muted, 'stroke-dasharray': '4 4' }));
      body.push(
        el('path', {
          d: `M${fmt(ax + size / 2 - 7)} ${fmt(cy)}H${fmt(ax + size / 2 + 7)}M${fmt(ax + size / 2)} ${fmt(cy - 7)}V${fmt(cy + 7)}`,
          stroke: c.muted,
          'stroke-width': 1.5,
          'stroke-linecap': 'round',
        }),
      );
      const tx = ax + size + 14;
      const open = Number(r.open) > 0 ? `${r.open} open` : '';
      body.push(
        textBlock(
          [
            { text: 'OPEN ROLE', size: 10, weight: 600, fill: c.muted, factor: 0.68, spacing: '0.06em' },
            { text: r.title || r.designation || 'Open role', size: 15, weight: 600, fill: c.text2, factor: 0.57 },
            { text: [r.unit_name, open].filter(Boolean).join(' · '), size: 12.5, weight: 400, fill: c.muted, factor: 0.52 },
          ],
          tx,
          b.y,
          b.h,
          b.x + b.w - 16 - tx,
        ),
      );
    } else {
      const n = byId.get(key) ?? {};
      body.push(el('rect', { x: b.x, y: b.y, width: b.w, height: b.h, rx: 16, fill: c.surface, stroke: c.line }));
      const size = b.h >= 112 ? 56 : 44;
      const ax = b.x + 16;
      const ay = b.y + (b.h - size) / 2;
      const src = avatars?.get?.(key);
      if (typeof src === 'string' && src.startsWith('data:image/')) {
        const id = `av${clip++}`;
        defs.push(el('clipPath', { id }, el('circle', { cx: ax + size / 2, cy: ay + size / 2, r: size / 2 })));
        body.push(
          el('image', {
            href: src,
            'xlink:href': src,
            x: ax,
            y: ay,
            width: size,
            height: size,
            preserveAspectRatio: 'xMidYMid slice',
            'clip-path': `url(#${id})`,
          }),
        );
      } else {
        body.push(el('circle', { cx: ax + size / 2, cy: ay + size / 2, r: size / 2, fill: c.canvas, stroke: c.line }));
        body.push(
          el(
            'text',
            {
              x: ax + size / 2,
              y: ay + size / 2 + size * 0.13,
              'font-size': Math.round(size * 0.36),
              'font-weight': 600,
              fill: c.text2,
              'text-anchor': 'middle',
            },
            xmlEscape(initials(n.name_en)),
          ),
        );
      }
      const tx = ax + size + 14;
      body.push(
        textBlock(
          [
            { text: (n.unit_name ?? '').toUpperCase(), size: 10, weight: 600, fill: c.muted, factor: 0.68, spacing: '0.06em' },
            { text: n.name_en || '—', size: b.depth === 0 && b.h >= 112 ? 17 : 15, weight: 600, fill: c.text, factor: 0.57 },
            { text: n.functional_title || n.designation || '', size: 12.5, weight: 400, fill: c.text2, factor: 0.52 },
            { text: tagsOf(n), size: 11, weight: 500, fill: c.muted, factor: 0.52 },
          ],
          tx,
          b.y,
          b.h,
          b.x + b.w - 16 - tx,
        ),
      );
    }
    parts.push(el('g', { class: 'card', 'data-id': key }, body.join('')));
  }

  return (
    `<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"${attrs({
      width: vb.w,
      height: vb.h,
      viewBox: `${fmt(vb.x)} ${fmt(vb.y)} ${fmt(vb.w)} ${fmt(vb.h)}`,
      'font-family': FONT,
    })}>` +
    (title ? el('title', {}, xmlEscape(title)) : '') +
    (defs.length ? `<defs>${defs.join('')}</defs>` : '') +
    parts.join('') +
    '</svg>'
  );
}

/**
 * Draw an SVG from buildSvg onto a canvas and return it as a PNG. Browser only. The scale is lowered when needed so the
 * canvas stays within `maxSide` px a side and `maxArea` px in all (the smallest limits browsers have).
 * @returns {Promise<Blob>}
 */
export function svgToPngBlob(svg, { scale = 2, maxSide = 16384, maxArea = 16777216 } = {}) {
  return new Promise((resolve, reject) => {
    const w = Number(/<svg[^>]*?\swidth="([\d.]+)"/.exec(svg)?.[1]);
    const h = Number(/<svg[^>]*?\sheight="([\d.]+)"/.exec(svg)?.[1]);
    if (!(w > 0) || !(h > 0)) {
      reject(new Error('The chart has no size'));
      return;
    }
    const s = Math.min(scale, maxSide / w, maxSide / h, Math.sqrt(maxArea / (w * h)));
    const url = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }));
    const img = new Image();
    img.onload = () => {
      try {
        const canvas = document.createElement('canvas');
        canvas.width = Math.max(1, Math.floor(w * s));
        canvas.height = Math.max(1, Math.floor(h * s));
        canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
        canvas.toBlob((blob) => {
          URL.revokeObjectURL(url);
          if (blob) resolve(blob);
          else reject(new Error('Could not make the image'));
        }, 'image/png');
      } catch (e) {
        URL.revokeObjectURL(url);
        reject(e);
      }
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error('Could not draw the chart'));
    };
    img.src = url;
  });
}
