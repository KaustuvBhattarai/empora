import { ActionIcon, Button, Group, Loader, Text, Tooltip } from '@mantine/core';
import { IconAlertTriangle, IconArrowsHorizontal, IconRefresh, IconZoomIn, IconZoomOut } from '@tabler/icons-react';
import * as pdfjs from 'pdfjs-dist/legacy/build/pdf.min.mjs';
import workerUrl from 'pdfjs-dist/legacy/build/pdf.worker.min.mjs?url';
import { useEffect, useRef, useState } from 'react';

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;

const ZOOMS = [0.5, 0.75, 1, 1.25, 1.5, 2];

/** Draw every page of `bytes` into new canvases `width` CSS pixels wide (nothing on screen changes until done). */
async function renderAll(bytes, width, cancelled) {
  const task = pdfjs.getDocument({ data: bytes.slice(), isEvalSupported: false, enableXfa: false });
  try {
    const doc = await task.promise;
    const out = [];
    for (let i = 1; i <= doc.numPages; i += 1) {
      if (cancelled()) return null;
      const page = await doc.getPage(i);
      const base = page.getViewport({ scale: 1 });
      const scale = width / base.width;
      const viewport = page.getViewport({ scale: scale * Math.min(window.devicePixelRatio || 1, 3) });
      const canvas = document.createElement('canvas');
      canvas.width = Math.floor(viewport.width);
      canvas.height = Math.floor(viewport.height);
      canvas.style.width = `${base.width * scale}px`;
      canvas.style.height = `${base.height * scale}px`;
      canvas.className = 'hj-pv-page';
      canvas.setAttribute('aria-label', `Page ${i} of ${doc.numPages}`);
      canvas.setAttribute('role', 'img');
      await page.render({ canvas, canvasContext: canvas.getContext('2d'), viewport }).promise;
      out.push(canvas);
    }
    return out;
  } finally {
    task.destroy?.().catch?.(() => undefined);
  }
}

/**
 * The PDF the server made, page by page. While a new one is on its way (`updating`) or drawing, the last one stays
 * on screen; `error` ({message, retry}) shows above it, with Retry when asking again may help (`onRetry`).
 * `notice` (a node) sits under the bar. Zoom: fit the width, or a fixed size.
 */
export function ComposePreview({ bytes, updating, error, onRetry, notice }) {
  const box = useRef(null);
  const pagesEl = useRef(null);
  const [zoom, setZoom] = useState('fit');
  const [width, setWidth] = useState(0);
  const [pages, setPages] = useState(0);
  const [drawing, setDrawing] = useState(false);

  // Fit width follows the panel's size.
  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === 'undefined') return undefined;
    let t = null;
    const ro = new ResizeObserver(([e]) => {
      clearTimeout(t);
      t = setTimeout(() => setWidth(Math.floor(e.contentRect.width)), 120);
    });
    ro.observe(el);
    return () => {
      clearTimeout(t);
      ro.disconnect();
    };
  }, []);

  // The scroll box's content width (its 16px gutters are padding), less a little for rounding.
  const target = zoom === 'fit' ? Math.max(240, width - 2) : Math.round(595 * (96 / 72) * zoom);
  const [current, setCurrent] = useState(1);
  // The page in the middle of the view, as the reader scrolls.
  const onScroll = () => {
    const box2 = box.current;
    const list = pagesEl.current?.children ?? [];
    if (!box2 || !list.length) return;
    const mid = box2.scrollTop + box2.clientHeight / 2;
    let n = 1;
    for (let i = 0; i < list.length; i += 1) if (list[i].offsetTop <= mid) n = i + 1;
    setCurrent(n);
  };

  useEffect(() => {
    if (!bytes || !target) return undefined;
    let stop = false;
    setDrawing(true);
    renderAll(bytes, target, () => stop)
      .then((canvases) => {
        if (stop || !canvases || !pagesEl.current) return;
        pagesEl.current.replaceChildren(...canvases);
        setPages(canvases.length);
      })
      .catch(() => undefined)
      .finally(() => !stop && setDrawing(false));
    return () => {
      stop = true;
    };
  }, [bytes, target]);

  const step = (d) => {
    const cur = zoom === 'fit' ? 1 : zoom;
    const i = ZOOMS.findIndex((z) => z >= cur);
    setZoom(ZOOMS[Math.min(Math.max((i < 0 ? ZOOMS.length - 1 : i) + d, 0), ZOOMS.length - 1)]);
  };

  const busy = updating || drawing;
  return (
    <div className="hj-pv">
      <div className="hj-pv-bar">
        <Text size="xs" c="dimmed" className="hj-pv-count" aria-live="polite">
          {busy ? (
            <>
              <Loader size={10} /> Updating…
            </>
          ) : pages ? (
            `Page ${Math.min(current, pages)} of ${pages}`
          ) : (
            'Preview'
          )}
        </Text>
        <Group gap={2} wrap="nowrap">
          <Tooltip label="Zoom out">
            <ActionIcon size="sm" variant="subtle" color="gray" aria-label="Zoom out" onClick={() => step(-1)}>
              <IconZoomOut size={15} />
            </ActionIcon>
          </Tooltip>
          <Tooltip label="Fit width">
            <ActionIcon
              size="sm"
              variant={zoom === 'fit' ? 'light' : 'subtle'}
              color="gray"
              aria-label="Fit width"
              aria-pressed={zoom === 'fit'}
              onClick={() => setZoom('fit')}
            >
              <IconArrowsHorizontal size={15} />
            </ActionIcon>
          </Tooltip>
          <Tooltip label="Zoom in">
            <ActionIcon size="sm" variant="subtle" color="gray" aria-label="Zoom in" onClick={() => step(1)}>
              <IconZoomIn size={15} />
            </ActionIcon>
          </Tooltip>
          <Text size="xs" c="dimmed" w={34} ta="right">
            {zoom === 'fit' ? 'Fit' : `${Math.round(zoom * 100)}%`}
          </Text>
        </Group>
      </div>
      {notice}
      {error ? (
        <div className="hj-pv-error" role="alert">
          <IconAlertTriangle size={15} stroke={1.8} />
          <Text size="xs" className="hj-pv-error-text">
            {error.message}
          </Text>
          {error.retry && onRetry ? (
            <Button size="compact-xs" variant="subtle" color="gray" leftSection={<IconRefresh size={12} />} onClick={onRetry}>
              Retry
            </Button>
          ) : null}
        </div>
      ) : null}
      <div ref={box} className="hj-pv-scroll" onScroll={onScroll}>
        {!bytes && !error ? (
          <Group justify="center" py="xl">
            <Loader size="sm" />
          </Group>
        ) : null}
        <div ref={pagesEl} className="hj-pv-pages" />
      </div>
    </div>
  );
}
