import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { avatarUrl } from '../../../api/people';
import { centerOn, fit, limitsFor, lodFor, makeCuller, viewRect, worldToScreen } from './camera';
import { connectorPaths } from './connectors';
import { buildSvg, svgToPngBlob } from './exportSvg';
import { navigate } from './keyboard';
import { layoutForest } from './layout';
import { OrgControls } from './OrgControls';
import { OrgMinimap } from './OrgMinimap';
import { OrgNode, OrgRoleNode } from './OrgNode';
import { ancestors, hiddenCount } from './tree';
import { useCamera } from './useCamera';

const CULL_ABOVE = 300;
const ENTRANCE_MAX = 200;
const KEYS = new Set(['ArrowDown', 'ArrowUp', 'ArrowLeft', 'ArrowRight', 'Home', ' ', 'Enter', 'Escape', '+', '=', '-', '0']);
const reducedMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
const contains = (a, b) => b.x >= a.x && b.y >= a.y && b.x + b.w <= a.x + a.w && b.y + b.h <= a.y + a.h;

function boundsOf(boxes, keys) {
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  for (const k of keys) {
    const b = boxes.get(k);
    if (!b) continue;
    x0 = Math.min(x0, b.x);
    y0 = Math.min(y0, b.y);
    x1 = Math.max(x1, b.x + b.w);
    y1 = Math.max(y1, b.y + b.h);
  }
  return x0 === Infinity ? null : { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
}

/**
 * The first view: the whole chart when it fits at a zoom where names can be read (compact cards or better). A chart
 * too big for that opens on its largest root and that person's reports, fitted across where they can be at that zoom,
 * with the root centred under the search and the rest of the chart below and to the sides (the minimap shows where).
 */
function openingView(lay, tree, size, pad) {
  const legible = size.w < 600 ? 0.4 : 0.45;
  const lim = limitsFor(lay.boxes.size);
  const all = fit(lay.bounds, size, pad, 1, lim);
  if (all.k >= legible) return all;
  // The biggest team's root (roots come largest first) and the people reporting to it.
  const root = tree.roots.find((r) => lay.boxes.has(r) && tree.children.has(r));
  if (!root) return all;
  const tb = boundsOf(lay.boxes, [root, ...(tree.children.get(root) ?? [])]);
  const rb = lay.boxes.get(root);
  const k = Math.min(1, Math.max(fit(tb, size, pad, 1, lim).k, legible));
  const below = size.w < 600 ? 76 : 96;
  return { k, x: size.w / 2 - (rb.x + rb.w / 2) * k, y: below - tb.y * k };
}

const f2 = (n) => Math.round(n * 100) / 100;

/**
 * One link of the selected person's chain: from a manager down to one report, on the same trunk, bus height, spine and
 * tick as the manager's connector (connectors.js), so the accent line lies exactly over the quiet one.
 */
function chainSegment(layout, edge, key, radius = 10) {
  const P = layout.boxes.get(edge.parent);
  const c = layout.boxes.get(key);
  const kids = edge.children.map((k) => layout.boxes.get(k)).filter(Boolean);
  if (!P || !c || !kids.length) return '';
  const px = P.x + P.w / 2;
  const py = P.y + P.h;
  const gap = Math.max(0, Math.min(...kids.map((b) => b.y)) - py);
  const midY = py + gap / 2;
  const rmax = Math.min(radius, gap / 4);
  let x = c.x + c.w / 2;
  let tail = `V${f2(c.y)}`;
  if (c.stacked) {
    const column = kids.filter((b) => b.stacked);
    const two = column.some((b) => b.col === 1);
    const left = Math.min(...column.map((b) => b.x));
    x = edge.spineX ?? (two ? (Math.max(...column.filter((b) => !b.col).map((b) => b.x + b.w)) + left) / 2 : left - 20);
    const reach = (b) => Math.abs((b.x + b.w / 2 >= x ? b.x : b.x + b.w) - x);
    const rt = Math.max(0, Math.min(radius, Math.min(...column.map(reach)) / 2));
    const dir = c.x + c.w / 2 >= x ? 1 : -1;
    const cy = c.y + c.h / 2;
    tail = `V${f2(cy - rt)}Q${f2(x)} ${f2(cy)} ${f2(x + dir * rt)} ${f2(cy)}H${f2(dir > 0 ? c.x : c.x + c.w)}`;
  }
  if (Math.abs(x - px) <= 0.5) return `M${f2(px)} ${f2(py)}V${f2(midY)}${tail}`;
  const dir = Math.sign(x - px);
  const r = Math.min(rmax, Math.abs(x - px) / 2);
  return `M${f2(px)} ${f2(py)}V${f2(midY - r)}Q${f2(px)} ${f2(midY)} ${f2(px + dir * r)} ${f2(midY)}H${f2(x - dir * r)}Q${f2(x)} ${f2(midY)} ${f2(x)} ${f2(midY + r)}${tail}`;
}

/**
 * The node view: a viewport (pointer, wheel, the dotted grid) holding one transformed world with the connector layer
 * and the cards, plus the floating controls and the minimap. The page owns the data, what is expanded and selected;
 * this owns the camera, level of detail, culling, keyboard focus and export.
 *
 * `request`: `{ n, kind: 'fly', id, pulse? }` or `{ n, kind: 'fit', keys? }`, handled once per `n` after the layout it
 * needs has been drawn.
 */
export function OrgCanvas({
  tree,
  expanded,
  openRoles,
  selected,
  matches,
  whosOut,
  request,
  title,
  onToggle,
  onSelect,
  onOpen,
  onOpenRole,
  controls,
}) {
  const camera = useCamera();
  const stageRef = useRef(null);
  const viewportRef = useRef(null);
  const worldRef = useRef(null);
  const gridRef = useRef(null);

  const layout = useMemo(() => layoutForest(tree, expanded, { openRoles: openRoles ?? [] }), [tree, expanded, openRoles]);
  const paths = useMemo(() => connectorPaths(layout), [layout]);
  const roles = useMemo(() => new Map((openRoles ?? []).map((r) => [`role:${r.id}`, r])), [openRoles]);
  const layoutRef = useRef(layout);
  layoutRef.current = layout;
  const treeRef = useRef(tree);
  treeRef.current = tree;

  // Where each drawn card sits among its siblings, for aria-setsize and aria-posinset.
  const place = useMemo(() => {
    const groups = new Map();
    const parentOf = new Map();
    for (const k of layout.boxes.keys()) {
      const r = roles.get(k);
      const p = r
        ? r.anchor_id != null
          ? String(r.anchor_id)
          : 'roles'
        : (tree.parent.get(k) ?? (tree.orphans.includes(k) ? 'orphans' : 'roots'));
      parentOf.set(k, p);
      if (!groups.has(p)) groups.set(p, []);
      groups.get(p).push(k);
    }
    const out = new Map();
    for (const list of groups.values()) list.forEach((k, i) => out.set(k, { setsize: list.length, posinset: i + 1 }));
    return out;
  }, [layout, roles, tree]);

  // The selected person's chain to the top, drawn over the quiet connectors in the accent colour.
  const chain = useMemo(() => (selected && tree.byId.has(selected) ? [...ancestors(tree, selected), selected] : []), [selected, tree]);
  const chainSet = useMemo(() => new Set(chain), [chain]);
  const chainD = useMemo(() => {
    let d = '';
    for (let i = 1; i < chain.length; i++) {
      const c = chain[i];
      if (!layout.boxes.has(c)) break;
      const edge = layout.edges.find((e) => e.parent === chain[i - 1] && e.children.includes(c));
      if (edge) d += chainSegment(layout, edge, c);
    }
    return d;
  }, [chain, layout]);

  // ---------------------------------------------------------------- camera, level of detail and culling
  useEffect(() => camera.attach(viewportRef.current, worldRef.current, gridRef.current), [camera]);
  useEffect(() => {
    camera.setBounds(layout.bounds);
    camera.setLimits(limitsFor(layout.boxes.size));
  }, [camera, layout]);

  const [lod, setLod] = useState('full');
  const culler = useMemo(() => (layout.boxes.size > CULL_ABOVE ? makeCuller(layout.boxes) : null), [layout]);
  const [shown, setShown] = useState(null);
  useEffect(() => {
    let kept = null;
    const update = (cam, size) => {
      setLod(lodFor(cam.k, layoutRef.current.boxes.size));
      if (!culler || !size.w) {
        setShown(null);
        return;
      }
      // Keep half a screen of cards around the view, and look again only when the view leaves that band.
      if (kept && contains(kept, viewRect(cam, size))) return;
      kept = viewRect(cam, size, Math.max(size.w, size.h) * 0.5);
      setShown(culler(kept));
    };
    update(camera.get(), camera.size());
    return camera.subscribe(update);
  }, [camera, culler]);

  // ---------------------------------------------------------------- first view and requests
  const handled = useRef(null);
  const fitted = useRef(false);
  const [pulse, setPulse] = useState(null);
  const requestRef = useRef(request);
  requestRef.current = request;
  const runView = useCallback(() => {
    const size = camera.size();
    if (!size.w) return;
    const lay = layoutRef.current;
    const pad = size.w < 600 ? 20 : 64;
    if (!fitted.current) {
      fitted.current = true;
      camera.set(openingView(lay, treeRef.current, size, pad), { free: true });
    }
    const r = requestRef.current;
    if (!r || handled.current === r.n) return;
    handled.current = r.n;
    const cam = camera.get();
    if (r.kind === 'fly') {
      const b = lay.boxes.get(r.id);
      if (!b) return;
      const k = Math.min(1.1, Math.max(cam.k, size.w < 600 ? 0.7 : 0.85));
      camera.set(centerOn(cam, b, size, k), { animate: !r.instant, ms: 640 });
      if (r.pulse) setPulse((p) => ({ id: r.id, n: (p?.n ?? 0) + 1 }));
    } else if (r.kind === 'fit') {
      const b = (r.keys && boundsOf(lay.boxes, r.keys)) || lay.bounds;
      camera.set(fit(b, size, pad, 1, limitsFor(lay.boxes.size)), { animate: !r.instant, ms: 560 });
    }
  }, [camera]);
  useEffect(() => camera.onResize(runView), [camera, runView]);
  useEffect(() => {
    runView();
  }, [layout, request, runView]);

  // Collapse and expand: the card that was toggled stays where it is on screen while the others glide.
  const anchor = useRef(null);
  const toggle = useCallback(
    (id) => {
      const b = layoutRef.current.boxes.get(id);
      if (b) anchor.current = { id, s: worldToScreen(camera.get(), b) };
      onToggle(id);
    },
    [camera, onToggle],
  );
  useLayoutEffect(() => {
    const a = anchor.current;
    if (!a) return;
    anchor.current = null;
    const b = layout.boxes.get(a.id);
    if (!b) return;
    const cam = camera.get();
    camera.set({ k: cam.k, x: a.s.x - b.x * cam.k, y: a.s.y - b.y * cam.k }, { animate: true, ms: 320, free: true });
  }, [layout, camera]);

  // The first drawing settles in, level by level (not for big charts, nor under reduced motion).
  const [entering, setEntering] = useState(() => layout.boxes.size <= ENTRANCE_MAX && !reducedMotion());
  useEffect(() => {
    if (!entering) return undefined;
    const t = setTimeout(() => setEntering(false), 1500);
    return () => clearTimeout(t);
  }, [entering]);

  // ---------------------------------------------------------------- selection and keyboard
  const [current, setCurrent] = useState(null);
  const [announce, setAnnounce] = useState('');
  const focusKey = current && layout.boxes.has(current) ? current : (selected ?? layout.boxes.keys().next().value);
  const selectedRef = useRef(selected);
  selectedRef.current = selected;
  const press = useCallback(
    (id) => {
      setCurrent(id);
      if (selectedRef.current === id) onOpen(id);
      else onSelect(id);
    },
    [onOpen, onSelect],
  );
  const openRole = useCallback((key) => onOpenRole?.(roles.get(key)), [onOpenRole, roles]);
  const pendingFocus = useRef(null);
  useEffect(() => {
    const id = pendingFocus.current;
    if (!id) return;
    const el = worldRef.current?.querySelector(`[data-key="${CSS.escape(id)}"]`);
    if (!el) return;
    pendingFocus.current = null;
    el.focus({ preventScroll: true });
    const b = layout.boxes.get(id);
    const size = camera.size();
    if (b && size.w && !contains(viewRect(camera.get(), size, -24), b))
      camera.set(centerOn(camera.get(), b, size), { animate: true, ms: 420 });
  });
  const onKeyDown = (e) => {
    if (!KEYS.has(e.key) || !e.target.closest?.('.oc-node') || e.altKey || e.ctrlKey || e.metaKey) return;
    e.preventDefault();
    const r = navigate({ tree, expanded, layout, current: focusKey, key: e.key });
    if (r.toggle) {
      toggle(r.toggle);
      const n = tree.byId.get(r.toggle);
      if (n) setAnnounce(`${n.name_en}: ${expanded.has(r.toggle) ? 'collapsed' : 'expanded'}`);
    }
    if (r.current) {
      setCurrent(r.current);
      pendingFocus.current = r.current;
    }
    if (r.open) {
      if (roles.has(r.open)) openRole(r.open);
      else onOpen(r.open);
    }
    if (r.clear) {
      onSelect(null);
      setAnnounce('Selection cleared');
    }
    if (r.zoom === 'in') camera.zoomBy(1.25);
    if (r.zoom === 'out') camera.zoomBy(0.8);
    if (r.zoom === 'fit') camera.set(fit(layout.bounds, camera.size(), 64, 1, limitsFor(layout.boxes.size)), { animate: true, ms: 520 });
    if (e.key === 'Enter' && !r.open && focusKey) press(focusKey);
  };
  // Focusing a card selects nothing; it moves the roving tab stop there.
  const onFocusNode = useCallback((id) => setCurrent(id), []);

  // ---------------------------------------------------------------- fullscreen and export
  const [full, setFull] = useState(false);
  useEffect(() => {
    const f = () => setFull(document.fullscreenElement === stageRef.current);
    document.addEventListener('fullscreenchange', f);
    return () => document.removeEventListener('fullscreenchange', f);
  }, []);
  const toggleFull = useCallback(() => {
    if (document.fullscreenElement) void document.exitFullscreen?.();
    else void stageRef.current?.requestFullscreen?.();
  }, []);
  const [exporting, setExporting] = useState(false);
  const exportAs = useCallback(
    async (kind) => {
      setExporting(true);
      try {
        const colors = kind === 'print' ? readColors(stageRef.current, 'light') : readColors(stageRef.current);
        const ids = [...layout.boxes.keys()].filter((k) => tree.byId.get(k)?.has_avatar);
        const avatars = await loadAvatars(ids);
        const svg = buildSvg({ layout, paths, byId: tree.byId, openRoles: openRoles ?? [], colors, avatars, title });
        const name = slug(title);
        if (kind === 'svg') download(new Blob([svg], { type: 'image/svg+xml' }), `${name}.svg`);
        else if (kind === 'png') download(await svgToPngBlob(svg, { scale: 2 }), `${name}.png`);
        else printSvg(svg, title);
        setAnnounce(kind === 'print' ? 'Opening the print dialog' : 'Chart exported');
      } catch {
        setAnnounce('The chart could not be exported. Try again.');
      } finally {
        setExporting(false);
      }
    },
    [layout, paths, tree, openRoles, title],
  );

  // ---------------------------------------------------------------- drawing
  const keys = useMemo(() => {
    if (!shown) return [...layout.boxes.keys()];
    const s = new Set(shown);
    if (selected && layout.boxes.has(selected)) s.add(selected);
    if (focusKey && layout.boxes.has(focusKey)) s.add(focusKey);
    return [...s];
  }, [layout, shown, selected, focusKey]);
  const b = layout.bounds;
  const pad = 16;

  return (
    <div className="oc-stage" ref={stageRef} data-full={full || undefined}>
      <div
        className="oc-viewport"
        ref={viewportRef}
        onScroll={(e) => {
          e.currentTarget.scrollTop = 0;
          e.currentTarget.scrollLeft = 0;
        }}
      >
        <div className="oc-grid" ref={gridRef} aria-hidden />
        <div
          className="oc-world"
          ref={worldRef}
          data-lod={lod}
          data-enter={entering || undefined}
          data-filtered={matches ? '' : undefined}
          role="tree"
          aria-label="Org chart. Arrow keys move between people, Space shows or hides a team, Enter opens a profile."
          onKeyDown={onKeyDown}
        >
          {layout.groups.map((g) => (
            <div
              key={g.id}
              className="oc-group"
              style={{ transform: `translate(${g.x}px, ${g.y}px)`, width: g.w, height: g.h }}
              aria-hidden
            >
              <span className="oc-group-label">{g.label}</span>
            </div>
          ))}
          <svg
            className="oc-links"
            aria-hidden
            style={{ left: b.x - pad, top: b.y - pad, width: b.w + pad * 2, height: b.h + pad * 2 }}
            viewBox={`${b.x - pad} ${b.y - pad} ${b.w + pad * 2} ${b.h + pad * 2}`}
          >
            {paths.map((p) => (
              <path key={p.parent} d={p.d} style={{ d: `path("${p.d}")` }} />
            ))}
            {chainD ? <path className="oc-chain" d={chainD} style={{ d: `path("${chainD}")` }} /> : null}
          </svg>
          {keys.map((k) => {
            const box = layout.boxes.get(k);
            const at = place.get(k) ?? { setsize: 1, posinset: 1 };
            const common = {
              id: k,
              x: box.x,
              y: box.y,
              w: box.w,
              h: box.h,
              level: box.depth + 1,
              setsize: at.setsize,
              posinset: at.posinset,
              current: k === focusKey,
              dim: matches ? !matches.has(k) : false,
              onFocusNode,
            };
            if (box.kind === 'role') return <OrgRoleNode key={k} {...common} role={roles.get(k) ?? {}} onOpen={openRole} />;
            const n = tree.byId.get(k);
            const kids = tree.children.get(k)?.length ?? 0;
            const open = expanded.has(k);
            return (
              <OrgNode
                key={k}
                {...common}
                root={box.depth === 0 && box.h > (layout.opts?.nodeH ?? 92)}
                stacked={box.stacked}
                n={n}
                reports={kids}
                kids={kids > 0}
                hidden={open ? 0 : hiddenCount(tree, expanded, k)}
                open={open}
                selected={k === selected}
                chain={chainSet.has(k) && k !== selected}
                away={whosOut?.get(k) ?? null}
                pulse={pulse?.id === k ? pulse.n : 0}
                onToggle={toggle}
                onPress={press}
                onOpen={onOpen}
              />
            );
          })}
        </div>
      </div>
      <OrgControls
        {...controls}
        camera={camera}
        full={full}
        onFull={toggleFull}
        onFit={() =>
          camera.set(fit(layout.bounds, camera.size(), camera.size().w < 600 ? 20 : 64, 1, limitsFor(layout.boxes.size)), {
            animate: true,
            ms: 560,
          })
        }
        onExport={exportAs}
        exporting={exporting}
      />
      <OrgMinimap camera={camera} layout={layout} chain={chain} />
      <div className="hj-visually-hidden" aria-live="polite">
        {announce}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- export helpers

const TOKENS = {
  canvas: '--hj-canvas',
  surface: '--hj-surface',
  line: '--hj-line',
  lineStrong: '--hj-line-strong',
  text: '--mantine-color-text',
  text2: '--hj-text-2',
  muted: '--hj-muted',
  accent: '--hj-accent',
};

/**
 * The theme's colours as values an exported file can carry. `scheme: 'light'` reads the light ones whatever is on
 * screen (paper is white): the document's scheme is switched and restored within one task, so nothing is painted.
 */
function readColors(el, scheme) {
  const root = document.documentElement;
  const before = root.getAttribute('data-mantine-color-scheme');
  const black = root.getAttribute('data-hj-dark');
  const swap = scheme && before !== scheme;
  if (swap) {
    root.setAttribute('data-mantine-color-scheme', scheme);
    root.removeAttribute('data-hj-dark');
  }
  const cs = getComputedStyle(el ?? root);
  const out = Object.fromEntries(Object.entries(TOKENS).map(([k, v]) => [k, cs.getPropertyValue(v).trim()]));
  if (swap) {
    root.setAttribute('data-mantine-color-scheme', before);
    if (black != null) root.setAttribute('data-hj-dark', black);
  }
  return out;
}

/** Photos as data URLs, so the file stands alone. Six at a time; a photo that fails falls back to initials. */
async function loadAvatars(ids) {
  const out = new Map();
  let i = 0;
  const worker = async () => {
    while (i < ids.length) {
      const id = ids[i++];
      try {
        const r = await fetch(avatarUrl(id), { credentials: 'include' });
        if (!r.ok) continue;
        const blob = await r.blob();
        out.set(
          id,
          await new Promise((resolve, reject) => {
            const fr = new FileReader();
            fr.onload = () => resolve(fr.result);
            fr.onerror = reject;
            fr.readAsDataURL(blob);
          }),
        );
      } catch {
        // initials instead
      }
    }
  };
  await Promise.all(Array.from({ length: Math.min(6, ids.length) }, worker));
  return out;
}

const slug = (s) =>
  String(s ?? 'org chart')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
    .slice(0, 48) || 'org-chart';

function download(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

/** Print or save as PDF: the chart alone on an A3 landscape page, from a frame the browser prints and then drops. */
function printSvg(svg, title) {
  const frame = document.createElement('iframe');
  frame.setAttribute('aria-hidden', 'true');
  frame.title = 'Print';
  Object.assign(frame.style, { position: 'fixed', right: '0', bottom: '0', width: '0', height: '0', border: '0' });
  const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
  frame.srcdoc = `<!doctype html><html><head><meta charset="utf-8"><title>${esc(title)}</title><style>
@page { size: A3 landscape; margin: 10mm; }
html, body { margin: 0; height: 100%; }
body { display: flex; align-items: center; justify-content: center; }
svg { width: 100%; height: 100%; max-height: 277mm; }
</style></head><body>${svg}</body></html>`;
  const drop = () => frame.remove();
  frame.onload = () => {
    const w = frame.contentWindow;
    w.addEventListener('afterprint', () => setTimeout(drop, 0));
    setTimeout(drop, 120000);
    w.focus();
    w.print();
  };
  document.body.appendChild(frame);
}
