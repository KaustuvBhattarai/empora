import {
  Anchor,
  Button,
  Group,
  Modal,
  Paper,
  Stack,
  Text,
  Textarea,
  TextInput,
  UnstyledButton,
} from '@mantine/core';
import { IconArrowLeft, IconArrowRight, IconCheck, IconFileTypePdf, IconPencil, IconSend } from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import { employees as empApi } from '../../api';
import { esign, SIGNER_COLORS } from '../../api/esign';
import { useAuth } from '../../auth/AuthProvider';
import { toast } from '../../lib/toast';
import { DateField } from '../BsDatePicker';
import { FileUpload } from '../FileUpload';
import { clearDraft, composeBody, draftKey, placementsFromPlaces } from './compose';
import { DocumentWorkspace } from './DocumentWorkspace';
import { FieldEditor } from './FieldEditor';
import { dateCalendar, FIELD_TYPES, kindOf } from './fields';
import { PeoplePanel } from './PeoplePanel';
import {
  addPeople,
  assignPlaces,
  dropWho,
  fieldSummary,
  moveSigner,
  peopleFromDraft,
  peopleProblem,
  setRole as withRole,
  signersBody,
  signingOrder,
  signs,
  unassignedPlaces,
} from './recipients';

const STEPS = ['Document', 'Recipients & fields', 'Review and send'];
/** HR's own fields ("Me") on the page. */
const ME_COLOR = '#495057';

const typing = (el) => el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));
const PLACE_NAME = { company: 'Company', recipient: 'Recipient' };

/**
 * Send a PDF for signing, in three steps: the document; the people (each signs or gets a copy, signers in order or
 * all at once) and where each signer signs and fills in; then the message and send. `draft` reopens a saved draft (its PDF stays). Shown in the page's
 * content area (in place of the list), not over it; Cancel or Escape goes back.
 *
 * The document is an uploaded PDF, or written from a sample in DocumentWorkspace: its places to sign come back as
 * fields, the recipient's for the employee it was written for, the company's for the signatory HR picks on step 2.
 * Everyone, signers and copies, gets the signed copy when all have signed.
 */
export function SendWizard({ draft, onClose, onSaved }) {
  const { user } = useAuth() ?? {};
  const [step, setStep] = useState(0);
  // How the document is made: 'upload' (a PDF) or 'write' (from a sample); a draft keeps its PDF.
  const [mode, setMode] = useState(draft ? 'upload' : null);
  // The written document (kept while the wizard is open, so going back reopens it), what was composed from it,
  // the composed places as fields per role, and the person chosen for each role.
  const [doc, setDoc] = useState(null);
  const [composedJson, setComposedJson] = useState(null);
  const [placed, setPlaced] = useState({ company: [], recipient: [] });
  const [who, setWho] = useState({ company: null, recipient: null });
  // Someone with fields is being made a copy: {i, name, n} until HR confirms their fields go.
  const [copyAsk, setCopyAsk] = useState(null);
  const [file, setFile] = useState(null);
  const [title, setTitle] = useState(draft?.title ?? '');
  const [message, setMessage] = useState(draft?.message ?? '');
  const [dueOn, setDueOn] = useState(draft?.dueOn ?? null);
  const [sequential, setSequential] = useState(draft?.sequential ?? false);
  // The people it goes to, signers in order: {employeeId, name, role: 'sign' | 'view', placements}.
  const [signers, setSigners] = useState(() => peopleFromDraft(draft));
  // Fields HR fills now ("Me"): placements with a value; printed into the document when it is sent.
  // A draft's own date fields come back with their calendar ('bs' or 'ad'; older drafts have none: AD).
  const [prefilled, setPrefilled] = useState(
    draft?.prefilled?.map((b) => (kindOf(b) === 'date' ? { ...b, calendar: dateCalendar(b) } : b)) ?? [],
  );
  const [employees, setEmployees] = useState([]);
  const [active, setActive] = useState(0);
  const [busy, setBusy] = useState(false);
  // Where the written document's title and actions go in the header row (the workspace fills them).
  const [titleSlot, setTitleSlot] = useState(null);
  const [actionSlot, setActionSlot] = useState(null);

  useEffect(() => {
    empApi
      .list({ status: 'active' })
      .then((r) => setEmployees(r.employees))
      .catch(() => setEmployees([]));
  }, []);

  // Who fields can be given to, each with a colour: the people (copies too, with none), then "Me".
  const roles = useMemo(
    () => [
      ...signers.map((s, i) => ({ ...s, key: s.employeeId, color: SIGNER_COLORS[i % SIGNER_COLORS.length], target: i })),
      { key: 'me', name: 'Me (fill now)', me: true, placements: prefilled, color: ME_COLOR, target: 'me' },
    ],
    [signers, prefilled],
  );

  const setRole = (i, fn) => {
    const t = roles[i]?.target;
    if (t === 'me') setPrefilled((p) => fn({ placements: p }).placements);
    else setSigners((xs) => xs.map((s, j) => (j === t ? fn(s) : s)));
  };

  const pdfUrl = draft ? esign.originalUrl(draft.id) : file ? esign.uploadUrl(file.id) : null;

  // The written document changed after it was made into a PDF: it must be made again before going on.
  const docJson = useMemo(() => (mode === 'write' && doc ? JSON.stringify(composeBody(doc)) : null), [mode, doc]);
  const stale = mode === 'write' && (!file || docJson !== composedJson);
  // Composed places with nobody to sign them yet.
  const unassigned = unassignedPlaces(placed, who);

  const composed = (r, d) => {
    const boxes = placementsFromPlaces(r.places);
    const people = { ...who, recipient: d.employeeId && d.recipient !== 'external' ? { employeeId: d.employeeId, name: d.employeeName } : who.recipient };
    setFile({ id: r.file.id, filename: r.file.filename, bytes: r.file.bytes });
    setTitle(d.title.trim());
    setPlaced(boxes);
    setWho(people);
    setSigners((xs) => assignPlaces(xs, boxes, people));
    setComposedJson(JSON.stringify(composeBody(d)));
    toast.ok(
      r.places.length ? 'Document made. Its places to sign are already placed.' : 'Document made.',
    );
    setStep(1);
  };

  const choose = (role, id) => {
    const e = employees.find((x) => x.id === id);
    const people = { ...who, [role]: id ? { employeeId: id, name: e?.name_en ?? 'Employee' } : null };
    const next = assignPlaces(signers, placed, people);
    setWho(people);
    setSigners(next);
    if (id) setActive(Math.max(0, next.findIndex((p) => p.employeeId === id)));
  };

  // Changing the people: anyone no longer signing gives up the written document's places they were chosen for.
  const changePeople = (next) => {
    setSigners(next);
    setWho((w) => dropWho(w, next));
  };
  const addSomeone = (ids) => {
    const next = addPeople(signers, ids, employees);
    if (next === signers) return;
    changePeople(next);
    setActive(next.length - 1);
  };
  const roleFor = (i, role) => {
    const p = signers[i];
    if (role === 'view' && p.placements.length) return setCopyAsk({ i, name: p.name, n: p.placements.length });
    changePeople(withRole(signers, i, role));
  };
  const removeSomeone = (i) => {
    changePeople(signers.filter((_, j) => j !== i));
    if (active >= i && active > 0) setActive(active - 1);
  };

  const next = () => setStep(step + 1);

  // Escape goes back to the list (not while typing, in a menu, or on the field editor, where it lets go of a field).
  useEffect(() => {
    const key = (e) => {
      if (e.key !== 'Escape' || e.defaultPrevented || busy || step === 1 || typing(e.target)) return;
      if (document.querySelector('.mantine-Modal-root, .mantine-Popover-dropdown, .mantine-Menu-dropdown, .mantine-Combobox-dropdown')) return;
      onClose();
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [busy, step, onClose]);

  // What is missing before each step can be left.
  const blockers = [
    mode === 'write' && stale
      ? 'Write the document, then choose Use this document.'
      : !title.trim() || !(draft || file)
        ? 'Upload the PDF and give it a title.'
        : null,
    peopleProblem(signers, { unassigned, prefilled }),
    null,
  ];
  const canLeave = (i) => !blockers[i];

  const save = async (send) => {
    setBusy(true);
    try {
      const body = {
        title: title.trim(),
        message: message.trim() || null,
        sequential,
        dueOn: dueOn || null,
        send,
        // Each person's role; someone who gets a copy has no fields.
        signers: signersBody(signers),
        // A date keeps its calendar (AD or BS), so a draft reopens as it was.
        prefilled: prefilled.map((b) => ({
          page: b.page,
          kind: kindOf(b),
          label: b.label || null,
          value: b.value ?? '',
          x: b.x,
          y: b.y,
          w: b.w,
          h: b.h,
          ...(kindOf(b) === 'date' ? { calendar: dateCalendar(b) } : {}),
        })),
      };
      const r = draft ? await esign.update(draft.id, body) : await esign.create({ ...body, fileId: file?.id });
      toast.ok(send ? `${body.title} sent for signing.` : 'Draft saved.');
      if (mode === 'write') clearDraft(draftKey(user?.id));
      onSaved(r.request);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  const writing = step === 0 && mode === 'write';
  const order = signingOrder(signers);
  const signerCount = signers.filter(signs).length;
  const empOptions = employees.map((e) => ({ value: e.id, label: `${e.name_en} (${e.emp_code})` }));

  return (
    <div className="hj-sw-page hj-sw-focus">
      <div className="hj-sw-head">
        <div className="hj-sw-head-start">
          <Anchor component="button" type="button" size="sm" c="dimmed" onClick={() => !busy && onClose()} className="hj-sw-back">
            <IconArrowLeft size={14} /> Documents
          </Anchor>
          {writing ? (
            // The workspace puts its title here.
            <div className="hj-sw-slot" ref={setTitleSlot} />
          ) : step > 0 && title ? (
            <TextInput
              aria-label="Document title"
              variant="unstyled"
              className="hj-sw-title-input"
              value={title}
              maxLength={200}
              onChange={(e) => setTitle(e.currentTarget.value)}
            />
          ) : (
            <Text fw={600} size="sm" className="hj-sw-title" truncate>
              {draft ? 'Edit draft' : 'Send a document'}
            </Text>
          )}
        </div>
        <ol className="hj-sw-stepper" aria-label="Steps">
          {STEPS.map((s, i) => {
            const can = i !== step && (i < step || STEPS.slice(0, i).every((_, j) => canLeave(j)));
            return (
              <li key={s} data-state={i < step ? 'done' : i === step ? 'current' : 'todo'}>
                <UnstyledButton
                  className="hj-sw-step"
                  onClick={() => can && setStep(i)}
                  disabled={!can && i !== step}
                  aria-current={i === step ? 'step' : undefined}
                  aria-label={`Step ${i + 1} of ${STEPS.length}: ${s}${i < step ? ' (done)' : ''}`}
                  title={s}
                >
                  <span className="hj-sw-dot">{i < step ? <IconCheck size={11} stroke={3} /> : i + 1}</span>
                  <span className="hj-sw-step-label">{s}</span>
                </UnstyledButton>
              </li>
            );
          })}
        </ol>
        <div className="hj-sw-head-end" ref={setActionSlot} />
      </div>

      <div className="hj-sw-main">
        {step === 0 && !mode ? (
          <div className="hj-sw-choose">
            <UnstyledButton className="hj-sw-choice" onClick={() => setMode('upload')}>
              <IconFileTypePdf size={30} stroke={1.4} />
              <Text fw={700}>Upload a PDF</Text>
              <Text size="sm" c="dimmed">
                A document you already have, such as a signed-off contract. You place the signing fields yourself.
              </Text>
            </UnstyledButton>
            <UnstyledButton className="hj-sw-choice" onClick={() => setMode('write')}>
              <IconPencil size={30} stroke={1.4} />
              <Text fw={700}>Write from a sample</Text>
              <Text size="sm" c="dimmed">
                Start from an offer letter, contract or policy, fill in the details on your letterhead, and the places
                to sign are placed for you.
              </Text>
            </UnstyledButton>
          </div>
        ) : null}

        {step === 0 && mode === 'write' ? (
          <DocumentWorkspace
            doc={doc}
            setDoc={setDoc}
            onComposed={composed}
            onCancel={() => setMode('upload')}
            titleSlot={titleSlot}
            actionSlot={actionSlot}
          />
        ) : null}

        {step === 0 && mode === 'upload' ? (
          <div className="hj-sw-narrow">
            <Stack gap="md">
              {!draft ? (
                <div>
                  <Group justify="space-between" mb={4}>
                    <Text size="sm" fw={500}>
                      PDF to sign
                    </Text>
                    <Anchor component="button" type="button" size="xs" onClick={() => setMode('write')}>
                      Write from a sample instead
                    </Anchor>
                  </Group>
                  <FileUpload
                    purpose="signature_document"
                    accept="application/pdf"
                    value={file}
                    onChange={(f) => {
                      setFile(f);
                      if (f && !title.trim()) setTitle((f.filename ?? f.name ?? '').replace(/\.pdf$/i, ''));
                    }}
                    label="Upload PDF (max 4 MB)"
                  />
                </div>
              ) : null}
              <TextInput
                label="Title"
                required
                value={title}
                onChange={(e) => setTitle(e.currentTarget.value)}
                maxLength={200}
                placeholder="Employment agreement"
              />
            </Stack>
          </div>
        ) : null}

        {step === 1 && pdfUrl ? (
          <FieldEditor
            url={pdfUrl}
            roles={roles}
            active={Math.min(active, roles.length - 1)}
            setActive={setActive}
            onChangeRole={setRole}
            ghosts={unassigned.flatMap((r) =>
              placed[r].map((box) => ({ box, label: `${PLACE_NAME[r]} ${FIELD_TYPES[kindOf(box)].label.toLowerCase()}: choose who` })),
            )}
            panel={
              <PeoplePanel
                roles={roles}
                active={Math.min(active, roles.length - 1)}
                onSelect={setActive}
                people={signers}
                empOptions={empOptions}
                onAdd={addSomeone}
                onRole={roleFor}
                onMove={(i, d) => {
                  const moved = moveSigner(signers, i, d);
                  setSigners(moved);
                  if (active === i) setActive(moved.findIndex((p) => p.employeeId === signers[i].employeeId));
                }}
                onRemove={removeSomeone}
                sequential={sequential}
                setSequential={setSequential}
                placed={placed}
                who={who}
                onChoose={choose}
              />
            }
          />
        ) : null}

        {step === 2 ? (
          <div className="hj-sw-narrow">
            <Stack gap="md">
              <Textarea
                label="Message"
                description="Shown above the document when people open it."
                value={message}
                onChange={(e) => setMessage(e.currentTarget.value)}
                maxLength={2000}
                autosize
                minRows={2}
              />
              <DateField label="Sign by" description="Reminders go out two days before and after." value={dueOn} onChange={setDueOn} />
              <Paper withBorder p="md" radius="md">
                <Text fw={600} mb="sm">
                  {title}
                </Text>
                <Stack gap="md">
                  <ReviewGroup
                    title={sequential && signerCount > 1 ? 'Signs, in this order' : 'Signs'}
                    rows={roles
                      .filter((r) => !r.me && signs(r))
                      .map((r) => ({ ...r, n: sequential && signerCount > 1 ? order[r.employeeId] : null, note: fieldSummary(r.placements) }))}
                  />
                  {roles.some((r) => !r.me && !signs(r)) ? (
                    <ReviewGroup
                      title="Gets a copy"
                      rows={roles.filter((r) => !r.me && !signs(r)).map((r) => ({ ...r, copy: true, note: 'Told when it is sent' }))}
                    />
                  ) : null}
                  {prefilled.length ? (
                    <ReviewGroup title="You fill in now" rows={[{ ...roles[roles.length - 1], name: 'Your own fields', note: fieldSummary(prefilled) }]} />
                  ) : null}
                </Stack>
                <Text size="sm" c="dimmed" mt="md">
                  Everyone gets the signed copy when all have signed.
                </Text>
              </Paper>
            </Stack>
          </div>
        ) : null}
      </div>

      {step === 0 && mode !== 'upload' ? null : (
      <Group justify="space-between" className="hj-sw-foot">
        <Button variant="default" leftSection={<IconArrowLeft size={16} />} onClick={() => (step ? setStep(step - 1) : onClose())} disabled={busy}>
          {step ? 'Back' : 'Cancel'}
        </Button>
        <Group gap="xs">
          {blockers[step] ? (
            <Text size="sm" c={step === 1 && unassigned.length ? 'orange' : 'dimmed'} visibleFrom="sm" role="status">
              {blockers[step]}
            </Text>
          ) : null}
          {step >= 1 ? (
            <Button variant="default" onClick={() => save(false)} loading={busy} disabled={!canLeave(0) || !signers.some(signs)}>
              Save draft
            </Button>
          ) : null}
          {step < 2 ? (
            <Button rightSection={<IconArrowRight size={16} />} onClick={next} disabled={!canLeave(step)}>
              Next
            </Button>
          ) : (
            <Button leftSection={<IconSend size={16} />} onClick={() => save(true)} loading={busy} disabled={![0, 1].every(canLeave)}>
              Send
            </Button>
          )}
        </Group>
      </Group>
      )}
      <Modal opened={!!copyAsk} onClose={() => setCopyAsk(null)} title={copyAsk ? `Remove their ${copyAsk.n} field${copyAsk.n === 1 ? '' : 's'}?` : ''} centered>
        <Stack gap="md">
          <Text size="sm">
            {copyAsk?.name} will only get a copy, so they fill in nothing. Their fields are removed from the document.
          </Text>
          <Group justify="flex-end" gap="xs">
            <Button variant="default" onClick={() => setCopyAsk(null)}>
              Keep as signer
            </Button>
            <Button
              color="red"
              onClick={() => {
                changePeople(withRole(signers, copyAsk.i, 'view'));
                setCopyAsk(null);
              }}
            >
              Remove fields
            </Button>
          </Group>
        </Stack>
      </Modal>
    </div>
  );
}

/** One group on the review: each person with their colour, place in the order, and what they do. */
function ReviewGroup({ title, rows }) {
  return (
    <div>
      <Text size="sm" fw={600} mb={6}>
        {title}
      </Text>
      <Stack gap={6}>
        {rows.length ? (
          rows.map((r) => (
            <Group key={r.key} gap={8} wrap="nowrap">
              <span className="hj-pp-badge" data-dot={r.n ? undefined : true} data-copy={r.copy || undefined} style={{ '--c': r.color }}>
                {r.n ?? null}
              </span>
              <Text size="sm" style={{ flex: 1 }} truncate>
                {r.name}
              </Text>
              <Text size="xs" c="dimmed">
                {r.note}
              </Text>
            </Group>
          ))
        ) : (
          <Text size="sm" c="dimmed">
            Nobody yet.
          </Text>
        )}
      </Stack>
    </div>
  );
}
