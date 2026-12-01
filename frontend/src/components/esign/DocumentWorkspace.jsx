import { Alert, Badge, Button, Menu, Tabs, Text, TextInput, UnstyledButton } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { IconArrowLeft, IconCheck, IconChevronRight, IconDots, IconPencil, IconTemplate } from '@tabler/icons-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { errorMessage } from '../../api/client';
import { esign } from '../../api/esign';
import { useAuth } from '../../auth/AuthProvider';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { ChipEditor } from './ChipEditor';
import { ComposePreview } from './ComposePreview';
import { addInput, BODY_MAX, clearDraft, fieldType, isEmployeeDetail, tokenKeys, composeBody, draftKey, loadDraft, missingDetails, resolveChip, saveDraft, switchDateType, toFill } from './compose';
import { DocumentEditor } from './DocumentEditor';
import { FillInPanel, LetterheadPanel } from './DocumentSidePanel';
import { pngDataUrl } from './images';
import { RecipientPicker } from './RecipientPicker';
import { RECIPIENT_TAG, SamplePicker } from './SamplePicker';
import './compose.css';

const PREVIEW_DELAY = 700;
const SAVE_DELAY = 800;
const PNG = /^data:image\/(png|jpeg|gif);base64,/;
/** The editor's share of the width (percent), kept between visits; the splitter moves it. */
const SPLIT_KEY = 'empora.esign.compose.split';
const SPLIT_MIN = 35;
const SPLIT_MAX = 70;
const readSplit = () => {
  try {
    const n = Number(globalThis.localStorage?.getItem(SPLIT_KEY));
    return n >= SPLIT_MIN && n <= SPLIT_MAX ? n : 55;
  } catch {
    return 55;
  }
};

/** A new document from a sample (null: a blank page), with the company's letterhead. */
function newDoc(sample, letterhead) {
  const inputs = (sample?.inputs ?? []).map((i) => ({ ...i }));
  const values = Object.fromEntries(inputs.filter((i) => i.default).map((i) => [i.key, String(i.default)]));
  return {
    sampleId: sample?.id ?? null,
    recipient: sample?.recipient ?? 'employee',
    title: sample?.title ?? 'Untitled document',
    body: sample?.body ?? '<p><br></p>',
    inputs,
    values,
    letterhead: { ...letterhead },
    pageSize: 'A4',
    employeeId: null,
    employeeName: null,
    employeeCode: null,
  };
}

/** The preview's error in words: the server's own for a request it refused, a calm one when it did not answer. */
function previewError(e) {
  const status = e?.status;
  if (status === 400 || status === 413 || status === 422) return { message: errorMessage(e), retry: false };
  if (status && status < 500 && status !== 408) return { message: errorMessage(e), retry: true };
  return { message: "Preview isn't available right now — the server didn't answer.", retry: true };
}

/**
 * Inline in the send wizard's content area (not an overlay of its own).
 * Write the document to sign from a sample: pick a sample (or a blank page), edit it like a page in a word processor
 * on the left, with Preview, Fill in and Letterhead on the right, then "Use this document" makes the PDF and hands it
 * to the send wizard (`onComposed(result, doc)`). `doc`/`setDoc` live in the wizard, so going back reopens the same
 * document; an unsaved one is also kept in the browser and offered again.
 */
export function DocumentWorkspace({ doc, setDoc, onComposed, onCancel, titleSlot, actionSlot }) {
  const { user } = useAuth() ?? {};
  const key = draftKey(user?.id);
  const narrow = useMediaQuery('(max-width: 1000px)');
  const [picking, setPicking] = useState(!doc);
  const [editorKey, setEditorKey] = useState(0);
  const [loadingSample, setLoadingSample] = useState(null);
  const [tab, setTab] = useState('preview');
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [saved] = useState(() => (doc ? null : loadDraft(key)));
  const [offer, setOffer] = useState(!!saved);
  const [split, setSplit] = useState(readSplit);
  const editorApi = useRef(null);
  const grid = useRef(null);

  const setup = useQuery(() => esign.composeSetup(), []);
  const samples = useQuery(() => esign.samples(), []);

  // The company's letterhead, its logo redrawn as a PNG (an SVG logo cannot go into the PDF as it is).
  const [letterhead, setLetterhead] = useState(null);
  useEffect(() => {
    const lh = setup.data?.letterhead;
    if (!lh) return;
    let gone = false;
    (async () => {
      const logo = lh.logo && !PNG.test(lh.logo) ? await pngDataUrl(lh.logo, 600) : lh.logo;
      if (!gone) setLetterhead({ show: lh.show !== false, logo: logo ?? '', name: lh.name ?? '', lines: lh.lines ?? [], accent: lh.accent ?? '' });
    })();
    return () => {
      gone = true;
    };
  }, [setup.data]);

  const update = useCallback((fn) => setDoc((d) => (d ? fn(d) : d)), [setDoc]);
  const start = (d) => {
    setDoc(d);
    setEditorKey((k) => k + 1);
    setPicking(false);
    setOffer(false);
    setTab('preview');
  };

  const pick = async (sample) => {
    if (!letterhead) return;
    if (!sample) return start(newDoc(null, letterhead));
    setLoadingSample(sample.id);
    try {
      const r = await esign.sample(sample.id);
      start(newDoc(r.sample, letterhead));
    } catch (e) {
      toast.err(e, 'Sample not opened');
    } finally {
      setLoadingSample(null);
    }
  };

  const restore = () => {
    const lh = saved.letterhead ?? {};
    start({
      ...newDoc(null, letterhead ?? {}),
      ...saved,
      letterhead: lh.logoDropped ? { ...lh, logo: letterhead?.logo ?? '', logoDropped: undefined } : lh,
    });
  };

  // Keep the unsaved document in the browser.
  useEffect(() => {
    if (!doc) return undefined;
    const t = setTimeout(() => saveDraft(key, doc), SAVE_DELAY);
    return () => clearTimeout(t);
  }, [doc, key]);

  // The preview: asked for a moment after the last change; an answer that is no longer wanted is dropped. The last
  // good one stays on screen when the next fails.
  const payload = useMemo(() => (doc ? composeBody(doc) : null), [doc]);
  const payloadJson = useMemo(() => (payload ? JSON.stringify(payload) : ''), [payload]);
  const [bytes, setBytes] = useState(null);
  const [missing, setMissing] = useState([]);
  const [error, setError] = useState(null);
  const [updating, setUpdating] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const tooBig = payload && payload.body.length > BODY_MAX;
  useEffect(() => {
    if (!payloadJson || picking) return undefined;
    if (tooBig) {
      setError({ message: 'The document is too large (more than 3 MB, pictures included). Use smaller or fewer pictures.', retry: false });
      return undefined;
    }
    const ctrl = new AbortController();
    setUpdating(true);
    const t = setTimeout(async () => {
      try {
        const r = await esign.composePreview(JSON.parse(payloadJson), ctrl.signal);
        const data = new Uint8Array(await r.blob.arrayBuffer());
        if (ctrl.signal.aborted) return;
        setBytes(data);
        setMissing(missingDetails(r.headers?.get('X-Missing-Details')));
        setError(null);
      } catch (e) {
        if (!ctrl.signal.aborted) setError(previewError(e));
      } finally {
        if (!ctrl.signal.aborted) setUpdating(false);
      }
    }, PREVIEW_DELAY);
    return () => {
      clearTimeout(t);
      ctrl.abort();
    };
  }, [payloadJson, picking, tooBig, attempt]);

  // Names for the chips and the insert menu.
  const labels = useMemo(() => {
    const m = {};
    for (const p of setup.data?.placeholders ?? []) m[p.key] = p.label;
    for (const p of setup.data?.places ?? []) m[p.key] = p.label;
    for (const m2 of missing) m[m2.key] ??= m2.label;
    for (const i of doc?.inputs ?? []) m[`input.${i.key}`] = i.label;
    return m;
  }, [setup.data, doc?.inputs, missing]);
  const details = useMemo(() => {
    const groups = (setup.data?.groups ?? []).map((g) => ({
      group: g.id,
      label: g.label,
      items: (setup.data?.placeholders ?? []).filter((p) => p.group === g.id),
    }));
    const blanks = (doc?.inputs ?? []).map((i) => ({ key: `input.${i.key}`, label: i.label }));
    return [...(blanks.length ? [{ group: 'input', label: "This document's fields", items: blanks }] : []), ...groups].filter((g) => g.items.length);
  }, [setup.data, doc?.inputs]);

  // What still has to be filled in, and what each chip shows (a value the workspace knows, else a short label).
  const fills = useMemo(() => (doc ? toFill(doc, missing) : []), [doc, missing]);
  const companyName = setup.data?.letterhead?.name ?? null;
  // Each detail's placeholder type from setup ('bs_date', 'date' or 'text').
  const types = useMemo(() => Object.fromEntries((setup.data?.placeholders ?? []).map((p) => [p.key, p.type])), [setup.data]);
  const ctx = useMemo(
    () => ({
      labels,
      values: doc?.values,
      inputs: doc?.inputs,
      employee: doc?.recipient !== 'external' && doc?.employeeName ? { name: doc.employeeName, code: doc.employeeCode } : null,
      company: { name: companyName },
      logo: !!doc?.letterhead?.logo,
      missing: fills.map((f) => f.key),
      types,
    }),
    [types, labels, doc?.values, doc?.inputs, doc?.recipient, doc?.employeeName, doc?.employeeCode, doc?.letterhead?.logo, companyName, fills],
  );
  const chipOf = useCallback((k) => resolveChip(k, ctx), [ctx]);

  // The recipient: one place for it (the header's picker, Fill in and a chip's popover all set it). With nobody chosen
  // and employee details in the text, guided fill stops at the picker first.
  const pickerRef = useRef(null);
  const [pickerVisited, setPickerVisited] = useState(false);
  const groupOf = useMemo(() => Object.fromEntries((setup.data?.placeholders ?? []).map((p) => [p.key, p.group])), [setup.data]);
  const bodyKeys = useMemo(() => tokenKeys(doc?.body ?? ''), [doc?.body]);
  const forEmployee = !!doc && doc.recipient !== 'external';
  const needsPerson = forEmployee && !doc?.employeeId && bodyKeys.some((k) => isEmployeeDetail(k, groupOf));
  const setEmployee = useCallback(
    (id, e) => update((d) => ({ ...d, employeeId: id ?? null, employeeName: e?.name_en ?? null, employeeCode: e?.emp_code ?? null })),
    [update],
  );

  const onBody = useCallback((html) => update((d) => (d.body === html ? d : { ...d, body: html })), [update]);
  const insert = (k) => editorApi.current?.insertToken(k);
  const setValue = (k, v) => update((d) => ({ ...d, values: { ...d.values, [k]: v } }));
  // "Add field": a new blank of that type, its key from the label; the editor puts its chip in.
  const newField = (type, label) => {
    if (!doc) return null;
    const [next, token] = addInput(doc, label, type);
    setDoc(next);
    return token;
  };
  // The next (or previous) detail to fill in, in document order; the Fill in tab when none is in the text.
  const nextMissing = (dir = 1) => {
    if (needsPerson && (!pickerVisited || !fills.length) && pickerRef.current) {
      setPickerVisited(true);
      pickerRef.current.focus();
      return;
    }
    if (!fills.length) return;
    if (narrow && tab !== 'edit') setTab('edit');
    if (!editorApi.current?.nextMissing(dir)) setTab('fill');
  };

  const setLetterheadPatch = useCallback((patch) => update((d) => ({ ...d, letterhead: { ...d.letterhead, ...patch } })), [update]);

  const renderChip = (k, { close, remove, replace, step }) => {
    const input = k.startsWith('input.') ? (doc?.inputs ?? []).find((i) => i.key === k.slice(6)) : null;
    const valueKey = input ? input.key : k;
    return (
      <ChipEditor
        chipKey={k}
        label={labels[k] ?? k}
        info={chipOf(k)}
        input={input}
        type={fieldType(k, { inputs: doc?.inputs, types })}
        value={doc?.values?.[valueKey] ?? input?.default ?? ''}
        onValue={(v) => setValue(valueKey, v)}
        onRemove={remove}
        onDone={close}
        onReplace={replace}
        onStep={fills.length ? step : null}
        onSwitchCalendar={input ? () => update((d) => switchDateType(d, input.key)) : null}
        employee={forEmployee && !doc?.employeeId && isEmployeeDetail(k, groupOf) ? { onPick: (id, e) => (setEmployee(id, e), close()) } : null}
      />
    );
  };

  const use = async () => {
    if (!doc) return;
    setBusy(true);
    try {
      const r = await esign.compose(composeBody(doc));
      onComposed(r, doc);
    } catch (e) {
      toast.err(e, 'Document not made');
    } finally {
      setBusy(false);
    }
  };

  // Keyboard: Ctrl/Cmd+Enter makes the document, Alt+N goes to the next detail to fill in (Alt+Shift+N: back).
  const keys = useRef({});
  keys.current = { use: picking || !doc || busy || !(doc.title ?? '').trim() || tooBig ? null : use, next: picking ? null : nextMissing };
  useEffect(() => {
    const down = (e) => {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && keys.current.use) {
        e.preventDefault();
        keys.current.use();
      } else if (e.altKey && e.code === 'KeyN' && keys.current.next) {
        e.preventDefault();
        keys.current.next(e.shiftKey ? -1 : 1);
      }
    };
    window.addEventListener('keydown', down);
    return () => window.removeEventListener('keydown', down);
  }, []);

  // The splitter: drag, or arrow keys when it has focus.
  const moveSplit = (n) => {
    const v = Math.round(Math.min(SPLIT_MAX, Math.max(SPLIT_MIN, n)));
    setSplit(v);
    try {
      globalThis.localStorage?.setItem(SPLIT_KEY, String(v));
    } catch {
      /* not kept */
    }
  };
  const drag = (e) => {
    const box = grid.current?.getBoundingClientRect();
    if (!box) return;
    e.preventDefault();
    const move = (ev) => moveSplit(((ev.clientX - box.left) / box.width) * 100);
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      document.body.style.removeProperty('cursor');
    };
    document.body.style.cursor = 'col-resize';
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  };

  // The title and actions sit in the wizard's header row when it gives places for them, else in a bar of their own.
  const head = (title, actions) =>
    titleSlot && actionSlot ? (
      <>
        {createPortal(title, titleSlot)}
        {createPortal(actions, actionSlot)}
      </>
    ) : (
      <div className="hj-ws-bar">
        {title}
        <span className="hj-ws-grow" />
        {actions}
      </div>
    );

  if (picking)
    return (
      <div className="hj-ws-root">
        {head(
          <Text fw={600} size="sm" truncate className="hj-ws-pick-title">
            Choose a sample to start from
          </Text>,
          doc ? (
            <Button size="compact-sm" variant="subtle" color="gray" leftSection={<IconArrowLeft size={14} />} onClick={() => setPicking(false)}>
              Back to my document
            </Button>
          ) : onCancel ? (
            <Button size="compact-sm" variant="subtle" color="gray" leftSection={<IconArrowLeft size={14} />} onClick={onCancel}>
              Upload a PDF instead
            </Button>
          ) : null,
        )}
        {setup.error ? <Alert color="red">{setup.error}</Alert> : null}
        {offer && saved ? (
          <div className="hj-ws-notice" data-tone="blue">
            <Text size="sm" className="hj-ws-grow" truncate>
              Restore “{saved.title || 'Untitled document'}”? It was not finished.
            </Text>
            <Button
              size="compact-sm"
              variant="subtle"
              color="gray"
              onClick={() => {
                clearDraft(key);
                setOffer(false);
              }}
            >
              Discard
            </Button>
            <Button size="compact-sm" onClick={restore} disabled={!letterhead}>
              Restore
            </Button>
          </div>
        ) : null}
        <SamplePicker data={samples.data} loading={samples.loading || !letterhead} error={samples.error} onPick={pick} busyId={loadingSample} />
      </div>
    );

  if (!doc) return null;

  const paneTab = tab === 'edit' && !narrow ? 'preview' : tab;
  const fillBadge = fills.length ? (
    <Badge size="xs" circle color="orange" variant="filled" aria-label={`${fills.length} to fill in`}>
      {fills.length}
    </Badge>
  ) : null;
  const tag = RECIPIENT_TAG[doc.recipient];

  // Guided fill, at the toolbar's right end: how many are left and Next (Shift+click or Alt+Shift+N: back).
  const guide = fills.length || needsPerson ? (
    <div className="hj-guide" data-tone="todo" role="status">
      <span className="hj-guide-count">{fills.length ? `${fills.length} to fill` : 'Choose the recipient'}</span>
      <Button
        size="compact-xs"
        color="orange"
        variant="filled"
        rightSection={<IconChevronRight size={12} />}
        onMouseDown={(e) => e.preventDefault()}
        onClick={(e) => nextMissing(e.shiftKey ? -1 : 1)}
        title="Go to the next detail to fill in (Alt+N)"
      >
        Next
      </Button>
    </div>
  ) : (
    <div className="hj-guide" data-tone="done" role="status">
      <IconCheck size={13} /> <span>All details filled</span>
    </div>
  );

  const tabs = (
    <Tabs value={narrow ? tab : paneTab} onChange={(v) => v && setTab(v)} variant="pills" radius="sm" className="hj-ws-tabs" keepMounted={false}>
      <Tabs.List grow={narrow}>
        {narrow ? <Tabs.Tab value="edit">Edit</Tabs.Tab> : null}
        {narrow ? (
          <>
            <Tabs.Tab value="fill" rightSection={fillBadge}>
              Fill in
            </Tabs.Tab>
            <Tabs.Tab value="preview">Preview</Tabs.Tab>
          </>
        ) : (
          <>
            <Tabs.Tab value="preview">Preview</Tabs.Tab>
            <Tabs.Tab value="fill" rightSection={fillBadge}>
              Fill in
            </Tabs.Tab>
          </>
        )}
        <Tabs.Tab value="letterhead">Letterhead</Tabs.Tab>
      </Tabs.List>
    </Tabs>
  );

  return (
    <div className="hj-ws-root">
      {head(
        <TextInput
          aria-label="Document title"
          placeholder="Untitled document"
          value={doc.title ?? ''}
          maxLength={200}
          onChange={(e) => {
            const title = e.currentTarget.value;
            update((d) => ({ ...d, title }));
          }}
          className="hj-ws-title"
          variant="unstyled"
          rightSection={<IconPencil size={13} className="hj-ws-title-pen" aria-hidden="true" />}
          rightSectionPointerEvents="none"
        />,
        <>
          {forEmployee ? (
            <RecipientPicker value={doc.employeeId} name={doc.employeeName} onChange={setEmployee} pickerRef={pickerRef} />
          ) : tag ? (
            <Badge size="sm" variant="light" color={tag.color} visibleFrom="lg" className="hj-ws-tag">
              {tag.label}
            </Badge>
          ) : null}
          <Menu withinPortal position="bottom-end" shadow="md" width={200}>
            <Menu.Target>
              <UnstyledButton className="hj-ws-more" aria-label="Document options: page size, change sample" title="Page size, change sample">
                <IconDots size={18} />
              </UnstyledButton>
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Label>Page size</Menu.Label>
              {(setup.data?.pageSizes ?? ['A4', 'Letter', 'Legal']).map((p) => (
                <Menu.Item
                  key={p}
                  leftSection={doc.pageSize === p ? <IconCheck size={14} /> : <span style={{ width: 14, display: 'inline-block' }} />}
                  onClick={() => update((d) => ({ ...d, pageSize: p }))}
                >
                  {p}
                </Menu.Item>
              ))}
              <Menu.Divider />
              <Menu.Item leftSection={<IconTemplate size={14} />} onClick={() => setPicking(true)}>
                Change sample
              </Menu.Item>
            </Menu.Dropdown>
          </Menu>
          <Button
            size="compact-sm"
            h={30}
            leftSection={<IconCheck size={14} />}
            onClick={use}
            loading={busy}
            disabled={!(doc.title ?? '').trim() || tooBig}
            title="Use this document (Ctrl+Enter)"
          >
            <span className="hj-ws-use-long">Use this document</span>
            <span className="hj-ws-use-short">Use</span>
          </Button>
        </>,
      )}
      {setup.error ? <Alert color="red">{setup.error}</Alert> : null}
      {narrow ? tabs : null}

      <div className="hj-ws" ref={grid} data-narrow={narrow ? true : undefined} style={{ '--ws-split': `${split}%` }}>
        <div className="hj-ws-edit" hidden={narrow && tab !== 'edit'}>
          <DocumentEditor
            key={editorKey}
            apiRef={editorApi}
            value={doc.body}
            onChange={onBody}
            chipOf={chipOf}
            details={details}
            pageSize={doc.pageSize}
            onNewField={newField}
            renderChip={renderChip}
            letterhead={doc.letterhead}
            onLetterhead={setLetterheadPatch}
            onLetterheadSettings={() => setTab('letterhead')}
            guide={guide}
          />
        </div>
        {!narrow ? (
          <div
            className="hj-ws-split"
            role="separator"
            aria-orientation="vertical"
            aria-label="Resize the editor and the side pane"
            aria-valuemin={SPLIT_MIN}
            aria-valuemax={SPLIT_MAX}
            aria-valuenow={split}
            tabIndex={0}
            onPointerDown={drag}
            onDoubleClick={() => moveSplit(55)}
            onKeyDown={(e) => {
              if (e.key === 'ArrowLeft') moveSplit(split - 2);
              if (e.key === 'ArrowRight') moveSplit(split + 2);
            }}
          />
        ) : null}
        {!narrow || tab !== 'edit' ? (
          <div className="hj-ws-pane">
            {!narrow ? <div className="hj-ws-pane-head">{tabs}</div> : null}
            <div className="hj-ws-pane-body" data-tab={paneTab}>
              {paneTab === 'preview' ? (
                <ComposePreview bytes={bytes} updating={updating} error={error} onRetry={() => setAttempt((n) => n + 1)} />
              ) : paneTab === 'fill' ? (
                <FillInPanel doc={doc} update={update} types={types} missing={missing} onInsert={insert} adding={adding} setAdding={setAdding} />
              ) : (
                <LetterheadPanel doc={doc} update={update} />
              )}
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}
