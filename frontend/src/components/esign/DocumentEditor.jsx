import { ActionIcon, Button, Group, Popover, SegmentedControl, Text, Tooltip } from '@mantine/core';
import { IconTrash } from '@tabler/icons-react';
import { useCallback, useEffect, useImperativeHandle, useRef, useState } from 'react';
import { toast } from '../../lib/toast';
import { chipHtml, ownParagraph, TOKEN_RE, tokensToChips } from './compose';
import { FIELD_MIME } from './FieldPalette';
import { EditorToolbar } from './EditorToolbar';
import { pictureFromFile } from './images';
import { LetterheadStrip } from './LetterheadStrip';

/* The browser's own editing commands, which every supported browser still implements for contenteditable. */
const run = (cmd, arg) => document.execCommand(cmd, false, arg);
const query = (cmd) => {
  try {
    return document.queryCommandState(cmd);
  } catch {
    return false;
  }
};

/** Page widths on screen (CSS pixels at 96 dpi) for each paper size. */
const PAGE_WIDTH = { A4: 794, Letter: 816, Legal: 816 };
const TABLE =
  '<table style="width:100%;border-collapse:collapse"><tbody>' +
  '<tr><td style="width:50%;border:1px solid #9aa2ad;padding:4px">&nbsp;</td><td style="width:50%;border:1px solid #9aa2ad;padding:4px">&nbsp;</td></tr>' +
  '<tr><td style="width:50%;border:1px solid #9aa2ad;padding:4px">&nbsp;</td><td style="width:50%;border:1px solid #9aa2ad;padding:4px">&nbsp;</td></tr>' +
  '</tbody></table><p><br></p>';
const PICTURE_SIZES = [
  { value: '25%', label: 'S' },
  { value: '50%', label: 'M' },
  { value: '75%', label: 'L' },
  { value: '100%', label: 'Full' },
];
const SELECTED = 'data-selected';
/** A logo that can go into a CSS url() as it is. */
const LOGO_SRC = /^data:image\/(png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]+$/;

/** The editor's HTML as the workspace keeps it (without the picture-selection mark). */
const htmlOf = (el) => (el?.innerHTML ?? '').replace(/ data-selected="1"/g, '');

/**
 * The document, edited like a page in a word processor. Placeholders and places to sign are chips (one block each,
 * not editable letter by letter). `value` is read when the editor mounts (give it a new `key` to load another
 * document); every change is reported to `onChange(html)`. `chipOf(key)` says what a chip shows ({text, title,
 * known}: a value the workspace knows, else a short label); `details` fills "Add field";
 * `onNewField(type, label)` adds a blank and gives its token key ("Add field"). Clicking a chip (or Enter on it) opens `renderChip(key, {close, remove, replace})`
 * in a popover beside it, to fill it in, replace it (`replace(html)`: a picture or text in its place) or remove it.
 * `letterhead`/`onLetterhead(patch)`/`onLetterheadSettings` draw and change the letterhead at the top of the page.
 * `guide` sits at the toolbar's right end. `apiRef.current`: insertToken(key) where the cursor was; openChip(key)
 * opens the first chip for that key; nextMissing(dir) goes to the next (1) or previous (-1) missing detail.
 */
export function DocumentEditor({
  value,
  onChange,
  chipOf,
  details,
  pageSize = 'A4',
  apiRef,
  onNewField,
  renderChip,
  guide,
  letterhead,
  onLetterhead,
  onLetterheadSettings,
}) {
  const el = useRef(null);
  const desk = useRef(null);
  // The chip being filled in: {key, node, top, left, height} (its place in the desk's scrolled content).
  const [chip, setChip] = useState(null);
  const range = useRef(null);
  const [state, setState] = useState({ block: 'p' });
  const [picture, setPicture] = useState(null);

  const changed = useCallback(() => onChange(htmlOf(el.current)), [onChange]);

  useEffect(() => {
    if (!el.current) return;
    el.current.innerHTML = tokensToChips(value ?? '', chipOf);
    try {
      run('defaultParagraphSeparator', 'p');
    } catch {
      /* older browsers keep their own */
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- loaded once; a new document remounts the editor
  }, []);

  // Chips follow what is known (the employee chosen, a blank filled in or renamed). Only what is shown changes:
  // the document keeps the plain token.
  useEffect(() => {
    for (const c of el.current?.querySelectorAll('[data-token]') ?? []) {
      const { text, title, known, state, logo } = chipOf(c.dataset.token);
      if (state && c.dataset.state !== state) c.dataset.state = state;
      if (logo) c.dataset.logo = '1';
      else delete c.dataset.logo;
      if (text && c.textContent !== text) c.textContent = text;
      if (title && c.title !== title) c.title = title;
      if (known) c.dataset.known = '1';
      else delete c.dataset.known;
    }
  }, [chipOf]);

  // Remember where the cursor is (the toolbar's menus take focus) and what the selection has, for the toolbar.
  useEffect(() => {
    const onSel = () => {
      const sel = window.getSelection();
      if (!sel?.rangeCount || !el.current?.contains(sel.anchorNode)) return;
      range.current = sel.getRangeAt(0).cloneRange();
      let node = sel.anchorNode.nodeType === 1 ? sel.anchorNode : sel.anchorNode.parentElement;
      let block = 'p';
      let align = 'left';
      while (node && node !== el.current) {
        if (/^H[1-3]$/.test(node.tagName) && block === 'p') block = node.tagName.toLowerCase();
        if (node.style?.textAlign && align === 'left') align = node.style.textAlign;
        node = node.parentElement;
      }
      setState({
        block,
        align,
        bold: query('bold'),
        italic: query('italic'),
        underline: query('underline'),
        strike: query('strikeThrough'),
        ul: query('insertUnorderedList'),
        ol: query('insertOrderedList'),
      });
    };
    document.addEventListener('selectionchange', onSel);
    return () => document.removeEventListener('selectionchange', onSel);
  }, []);

  const restore = () => {
    el.current?.focus();
    const sel = window.getSelection();
    if (range.current && sel && el.current?.contains(range.current.startContainer)) {
      sel.removeAllRanges();
      sel.addRange(range.current);
    } else if (sel && el.current) {
      // No cursor yet: put it at the end of the document.
      sel.selectAllChildren(el.current);
      sel.collapseToEnd();
    }
  };

  /** <font> made by the size and colour commands as <span style> (the server keeps spans, not font). */
  const fontsToSpans = (size) => {
    for (const f of [...(el.current?.querySelectorAll('font') ?? [])]) {
      const span = document.createElement('span');
      if (f.getAttribute('size') === '7' && size) span.style.fontSize = `${size}px`;
      if (f.getAttribute('color')) span.style.color = f.getAttribute('color');
      while (f.firstChild) span.appendChild(f.firstChild);
      f.replaceWith(span);
    }
  };

  const exec = (cmd, arg) => {
    restore();
    run('styleWithCSS', false);
    run(cmd, arg);
    changed();
  };

  const insertHtml = (html) => {
    restore();
    run('insertHTML', html);
    changed();
  };

  const ed = {
    exec,
    block: (tag) => exec('formatBlock', `<${tag}>`),
    fontSize: (px) => {
      exec('fontSize', '7');
      fontsToSpans(px);
      changed();
    },
    color: (c) => {
      exec('foreColor', c);
      fontsToSpans();
      changed();
    },
    table: () => insertHtml(TABLE),
    insertToken: (key) => {
      const chip = chipHtml(key, chipOf(key));
      // A place to sign stands alone in its own paragraph.
      insertHtml(ownParagraph(key) ? `<p>${chip}</p><p><br></p>` : `${chip}&nbsp;`);
    },
    /** From "Add field": {token} goes in as it is; {type, label} is a new blank first. */
    field: (f) => {
      if (f?.token) ed.insertToken(f.token);
      else if (f?.type) {
        const key = onNewField?.(f.type, f.label);
        if (key) ed.insertToken(key);
      }
    },
    picture: async (file) => {
      try {
        const { src, width } = await pictureFromFile(file);
        const w = Math.min(width, 600);
        insertHtml(`<p><img src="${src}" alt="" style="width:${w}px"></p>`);
      } catch (e) {
        toast.err(e, 'Picture not added');
      }
    },
  };

  const openChip = (node) => {
    const d = desk.current;
    if (!node || !d) return;
    const r = node.getBoundingClientRect();
    const dr = d.getBoundingClientRect();
    setChip({ key: node.dataset.token, node, top: r.top - dr.top + d.scrollTop, left: r.left - dr.left + d.scrollLeft, width: r.width, height: r.height });
  };
  const closeChip = (focus = true) => {
    const node = chip?.node;
    setChip(null);
    if (focus) (node?.isConnected ? node : el.current)?.focus();
  };
  const removeChip = () => {
    const node = chip?.node;
    setChip(null);
    if (node?.isConnected) {
      // The space typed after the chip goes with it.
      const next = node.nextSibling;
      if (next?.nodeType === 3 && /^[\u00a0 ]/.test(next.textContent)) next.textContent = next.textContent.slice(1);
      node.remove();
      changed();
    }
    el.current?.focus();
  };

  /** The chip in the text replaced with `html` (a picture or text); nothing when `html` is empty. */
  const replaceChip = (html) => {
    const node = chip?.node;
    setChip(null);
    if (!html || !node?.isConnected) return;
    const t = document.createElement('template');
    t.innerHTML = html;
    node.replaceWith(t.content);
    changed();
    el.current?.focus();
  };

  // A click outside the chip's popover (and outside menus it opened, such as a date picker) closes it.
  useEffect(() => {
    if (!chip) return undefined;
    const down = (e) => {
      if (e.target.closest?.('.mantine-Popover-dropdown, .mantine-Modal-root') || e.target === chip.node) return;
      setChip(null);
    };
    document.addEventListener('mousedown', down);
    return () => document.removeEventListener('mousedown', down);
  }, [chip]);

  // The next (or previous) missing detail in document order, from the chip open or last visited; wraps around.
  const lastChip = useRef(null);
  const nextMissing = (dir = 1) => {
    const list = [...(el.current?.querySelectorAll('[data-token][data-state="missing"]') ?? [])];
    if (!list.length) return false;
    const from = chip?.node ?? lastChip.current;
    let i = from ? list.indexOf(from) : -1;
    if (i < 0 && from?.isConnected) {
      // Not missing any more: the first one after it (or before it, going back).
      const after = list.findIndex((c) => from.compareDocumentPosition(c) & Node.DOCUMENT_POSITION_FOLLOWING);
      i = dir > 0 ? (after < 0 ? list.length : after) - 1 : after < 0 ? list.length : after;
    }
    const n = list.length;
    const target = list[(((i < 0 && dir < 0 ? 0 : i) + dir) % n + n) % n];
    lastChip.current = target;
    setChip(null);
    target.scrollIntoView({ block: 'center' });
    target.focus({ preventScroll: true });
    setTimeout(() => openChip(target), 60);
    return true;
  };

  useImperativeHandle(apiRef, () => ({
    nextMissing,
    insertToken: ed.insertToken,
    openChip: (key) => {
      const node = [...(el.current?.querySelectorAll('[data-token]') ?? [])].find((c) => c.dataset.token === key);
      if (!node) return false;
      node.scrollIntoView({ block: 'center' });
      setTimeout(() => openChip(node), 60);
      return true;
    },
  }));

  // Pictures: click one to size it (S, M, L, Full) or remove it.
  const select = (img) => {
    for (const x of el.current?.querySelectorAll(`[${SELECTED}]`) ?? []) x.removeAttribute(SELECTED);
    if (img) img.setAttribute(SELECTED, '1');
    setPicture(img);
  };
  const click = (e) => {
    const tok = e.target.closest?.('[data-token]');
    if (tok && el.current?.contains(tok)) {
      select(null);
      openChip(tok);
      return;
    }
    select(e.target.tagName === 'IMG' ? e.target : null);
  };
  // A field dragged from "Add field": it goes in where it was dropped.
  const drop = (e) => {
    const raw = e.dataTransfer?.getData(FIELD_MIME);
    if (!raw) return;
    e.preventDefault();
    let f;
    try {
      f = JSON.parse(raw);
    } catch {
      return;
    }
    const at = document.caretRangeFromPoint?.(e.clientX, e.clientY) ?? (() => {
      const p = document.caretPositionFromPoint?.(e.clientX, e.clientY);
      if (!p) return null;
      const r = document.createRange();
      r.setStart(p.offsetNode, p.offset);
      return r;
    })();
    if (at && el.current?.contains(at.startContainer)) range.current = at;
    ed.field(f);
  };
  const keyDown = (e) => {
    const tok = e.target.closest?.('[data-token]');
    if (tok && tok !== el.current && (e.key === 'Enter' || e.key === ' ')) {
      e.preventDefault();
      openChip(tok);
    } else if (tok && tok !== el.current && (e.key === 'Delete' || e.key === 'Backspace')) {
      e.preventDefault();
      tok.remove();
      changed();
      el.current?.focus();
    }
  };
  const sizePicture = (w) => {
    if (!picture) return;
    picture.style.width = w;
    picture.removeAttribute('width');
    picture.removeAttribute('height');
    changed();
  };
  const removePicture = () => {
    picture?.remove();
    select(null);
    changed();
  };

  const paste = (e) => {
    const files = [...(e.clipboardData?.files ?? [])].filter((f) => /^image\/(png|jpeg)$/.test(f.type));
    if (files.length) {
      e.preventDefault();
      files.forEach((f) => void ed.picture(f));
      return;
    }
    // Pasted {{tokens}} become chips once the browser has inserted the text.
    const text = e.clipboardData?.getData('text/plain') ?? '';
    if (new RegExp(TOKEN_RE.source).test(text)) {
      setTimeout(() => {
        if (!el.current) return;
        el.current.innerHTML = tokensToChips(el.current.innerHTML, chipOf);
        changed();
      }, 0);
    }
  };

  return (
    <div className="hj-doc-editor">
      <EditorToolbar ed={ed} state={state} details={details} guide={guide} />
      {picture ? (
        <Group gap="xs" className="hj-doc-picbar" wrap="nowrap">
          <Text size="xs" fw={600}>
            Picture size
          </Text>
          <SegmentedControl
            size="xs"
            data={PICTURE_SIZES}
            value={PICTURE_SIZES.some((s) => s.value === picture.style.width) ? picture.style.width : ''}
            onChange={sizePicture}
            aria-label="Picture size"
          />
          <Tooltip label="Remove picture">
            <ActionIcon variant="subtle" color="red" aria-label="Remove picture" onClick={removePicture}>
              <IconTrash size={16} />
            </ActionIcon>
          </Tooltip>
        </Group>
      ) : null}
      <div className="hj-doc-desk" ref={desk}>
        {chip && renderChip ? (
          <Popover
            opened
            closeOnClickOutside={false}
            position="bottom-start"
            shadow="md"
            width={300}
            withinPortal
            trapFocus
            returnFocus={false}
            closeOnEscape
          >
            <Popover.Target>
              <span className="hj-doc-anchor" style={{ top: chip.top, left: chip.left, width: chip.width, height: chip.height }} />
            </Popover.Target>
            <Popover.Dropdown p="xs" onKeyDown={(e) => e.key === 'Escape' && closeChip()}>
              {renderChip(chip.key, { close: () => closeChip(), remove: removeChip, replace: replaceChip, step: nextMissing })}
            </Popover.Dropdown>
          </Popover>
        ) : null}
        {letterhead && letterhead.show === false ? (
          <div className="hj-lh-off">
            <Text size="xs" c="dimmed">
              Letterhead off
            </Text>
            <Button size="compact-xs" variant="subtle" onClick={() => onLetterhead?.({ show: true })}>
              Turn on
            </Button>
          </div>
        ) : null}
        <div
          className="hj-doc-sheet"
          style={{
            '--page-w': `${PAGE_WIDTH[pageSize] ?? 794}px`,
            '--hj-logo': LOGO_SRC.test(letterhead?.logo ?? '') ? `url("${letterhead.logo}")` : 'none',
          }}
        >
          {letterhead && letterhead.show !== false ? (
            <LetterheadStrip letterhead={letterhead} onChange={onLetterhead} onSettings={onLetterheadSettings} />
          ) : null}
        <div
          ref={el}
          className="hj-doc-page"
          contentEditable
          suppressContentEditableWarning
          role="textbox"
          aria-multiline="true"
          aria-label="Document text"
          spellCheck
          tabIndex={0}
          onInput={changed}
          onClick={click}
          onPaste={paste}
          onKeyDown={keyDown}
          onDragOver={(e) => {
            if ([...(e.dataTransfer?.types ?? [])].includes(FIELD_MIME)) e.preventDefault();
          }}
          onDrop={drop}
          onBlur={() => changed()}
        />
        </div>
      </div>
    </div>
  );
}
