import {
  ActionIcon,
  Anchor,
  Button,
  Checkbox,
  Group,
  Modal,
  MultiSelect,
  NumberInput,
  Paper,
  ScrollArea,
  SegmentedControl,
  Select,
  Stack,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconPlus, IconSettings, IconX } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { employees } from '../../api';
import { documents } from '../../api/documents';
import { CASE_CATEGORY_LABEL, CASE_STATUS_LABEL, relations } from '../../api/relations';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { ErrorState, LoadingState } from '../../components/feedback';
import { FileUpload } from '../../components/FileUpload';
import { PageHeader } from '../../components/PageHeader';
import { PendingHrAction } from '../../components/people/PendingHrAction';
import { StatusPill } from '../../components/StatusBadge';
import {
  BLOCK_EFFECTS,
  BY_LABEL,
  DECIDE_EFFECTS,
  DEFAULT_LADDER,
  DELIVERY,
  EFFECTS,
  LADDER_LABEL,
  caseQuery,
  ladderBody,
  nextStep,
  stepBody,
  stepForm,
  stepOptions,
  stepReady,
  tabData,
} from '../../lib/disciplinaryLadder';
import { addDays, fmtAd, relativeTime, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const CATEGORIES = Object.keys(CASE_CATEGORY_LABEL).map((v) => ({ value: v, label: CASE_CATEGORY_LABEL[v] }));
const STATUS_TONE = { open: 'info', show_cause: 'warning', responded: 'info', decided: 'success', withdrawn: 'neutral' };
export const CaseStatusBadge = ({ status }) => <StatusPill tone={STATUS_TONE[status]}>{CASE_STATUS_LABEL[status] ?? status}</StatusPill>;

/** RigoHR's Notify to: the employees told a case was opened (not what it says). */
function NotifyPicker({ value, onChange }) {
  const q = useQuery(() => employees.list({ status: 'active' }), []);
  return (
    <MultiSelect
      label="Notify to"
      description="Told that a case was opened, not what it says."
      searchable
      clearable
      maxValues={20}
      placeholder={value.length ? undefined : 'Search by name or code'}
      data={(q.data?.employees ?? []).map((e) => ({ value: e.id, label: `${e.name_en} (${e.emp_code})` }))}
      value={value}
      onChange={onChange}
      nothingFoundMessage="No employee matches that search"
    />
  );
}

function OpenCase({ opened, onClose, onCreated, employeeId }) {
  const [emp, setEmp] = useState(employeeId ?? null);
  const [category, setCategory] = useState(null);
  const [date, setDate] = useState(todayNpt());
  const [incident, setIncident] = useState('');
  const [title, setTitle] = useState('');
  const [reportedBy, setReportedBy] = useState(null);
  const [notifyTo, setNotifyTo] = useState([]);
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  return (
    <Modal opened={opened} onClose={onClose} title="Open a disciplinary case" centered size="lg">
      <Stack>
        {employeeId ? null : <EmployeePicker value={emp} onChange={setEmp} required />}
        <TextInput label="Title" value={title} onChange={(e) => setTitle(e.currentTarget.value)} maxLength={160} />
        <Group grow>
          <Select label="Category" data={CATEGORIES} value={category} onChange={(v) => setCategory(v)} allowDeselect={false} required />
          <DateField label="Incident date" value={date} onChange={setDate} maxDate={todayNpt()} required />
        </Group>
        <Textarea
          label="What happened"
          description="Kept with HR. The employee sees this only if you send a show-cause notice that quotes it."
          value={incident}
          onChange={(e) => setIncident(e.currentTarget.value)}
          autosize
          minRows={4}
          maxLength={8000}
          required
        />
        <Group grow align="flex-start">
          <EmployeePicker label="Reported by" status="all" value={reportedBy} onChange={(v) => setReportedBy(v)} />
          <NotifyPicker value={notifyTo} onChange={setNotifyTo} />
        </Group>
        <FileUpload purpose="career_event" label="Attach a file" value={file} onChange={setFile} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button
            loading={busy}
            disabled={!emp || !category || !date || !incident.trim()}
            onClick={async () => {
              setBusy(true);
              try {
                const r = await relations.openCase({
                  employeeId: emp,
                  category: category,
                  incidentDate: date,
                  incident: incident.trim(),
                  ...(title.trim() ? { title: title.trim() } : {}),
                  ...(reportedBy ? { reportedById: reportedBy } : {}),
                  ...(notifyTo.length ? { notifyTo } : {}),
                  ...(file?.id ? { fileId: file.id } : {}),
                });
                toast.ok(`Case D-${r.number} opened.`);
                setIncident('');
                setTitle('');
                setReportedBy(null);
                setNotifyTo([]);
                setFile(null);
                onCreated(r.id);
              } catch (e) {
                toast.err(e);
              } finally {
                setBusy(false);
              }
            }}
          >
            Open case
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** The case's ladder (CH-18): each step with its date, the people, how a warning was delivered, the dates an action applies. */
function LadderSteps({ caseId, rung, steps }) {
  return (
    <Paper withBorder p="sm">
      <Group justify="space-between" mb="xs">
        <Text size="sm" fw={600}>
          Ladder
        </Text>
        <Text size="xs" c="dimmed">
          {LADDER_LABEL[rung] ?? ''}
        </Text>
      </Group>
      {steps.length ? (
        <Stack gap="sm">
          {steps.map((s) => {
            const facts = [
              s.by && BY_LABEL[s.kind] ? `${BY_LABEL[s.kind]} ${s.by}` : null,
              s.delivery ? (s.delivery === 'email' ? 'Delivered by e-mail' : 'Delivered in person') : null,
              s.effectiveFrom ? `Applies ${fmtAd(s.effectiveFrom)} to ${fmtAd(s.effectiveTo)}` : null,
            ].filter(Boolean);
            return (
              <div key={s.id}>
                <Group justify="space-between" wrap="nowrap" gap="xs">
                  <Text size="sm" fw={500}>
                    {s.label}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {fmtAd(s.date)}
                  </Text>
                </Group>
                {facts.length ? (
                  <Text size="xs" c="dimmed">
                    {facts.join(', ')}
                  </Text>
                ) : null}
                {s.note ? (
                  <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
                    {s.note}
                  </Text>
                ) : null}
                {s.file ? (
                  <Anchor size="xs" href={relations.caseFileUrl(caseId, s.file.id)} target="_blank" rel="noopener">
                    {s.file.filename}
                  </Anchor>
                ) : null}
              </div>
            );
          })}
        </Stack>
      ) : (
        <Text size="sm" c="dimmed">
          No steps yet. Add counselling, a verbal or written warning, or an action as the case goes on.
        </Text>
      )}
    </Paper>
  );
}

/** One step of the ladder, with what RigoHR's form for it asks. */
function StepForm({ k, act, ladder, steps, stages, step, setStep, busy, onSave, onDecide }) {
  const set = (patch) => setStep({ ...step, ...patch });
  const actions = stages.filter((s) => s.active && (BLOCK_EFFECTS.includes(s.effect) || DECIDE_EFFECTS.includes(s.effect)));
  const chosen = actions.find((s) => s.id === step.stageId) ?? null;
  const viaDecide = chosen && DECIDE_EFFECTS.includes(chosen.effect) ? chosen : null;
  const lastAction = [...steps].reverse().find((s) => s.kind === 'action' && BLOCK_EFFECTS.includes(s.stageEffect));
  // An action is a punishment: HR confirms the Labour Act's chance to explain where the case does not show it (Sec 135).
  const early = k.status === 'show_cause' && k.responseDue && k.responseDue >= todayNpt();
  const confirm = act.responseDays != null && (early || k.status === 'open');
  const close = step.kind === 'close';
  return (
    <Paper withBorder p="sm">
      <Stack gap="xs">
        <Select
          label="Step"
          data={stepOptions(ladder)}
          value={step.kind}
          allowDeselect={false}
          onChange={(v) => setStep({ ...stepForm(v, { today: todayNpt(), steps, levels: ladder.writtenLevels }), note: step.note })}
        />
        <Group grow align="flex-start">
          <DateField
            label={step.kind === 'action' ? 'Action date' : 'Date'}
            value={step.date}
            onChange={(v) => set({ date: v })}
            maxDate={todayNpt()}
            required
          />
          {close ? null : (
            <TextInput label={BY_LABEL[step.kind]} value={step.by} onChange={(e) => set({ by: e.currentTarget.value })} maxLength={120} />
          )}
        </Group>
        {step.kind === 'written' ? (
          <Group grow>
            <Select
              label="Level"
              data={ladder.writtenLevels.map((l, i) => ({ value: String(i + 1), label: l }))}
              value={step.level ? String(step.level) : null}
              onChange={(v) => set({ level: v ? Number(v) : null })}
              allowDeselect={false}
              required
            />
            <Select
              label="Delivered"
              data={DELIVERY}
              value={step.delivery}
              onChange={(v) => set({ delivery: v })}
              allowDeselect={false}
              required
            />
          </Group>
        ) : null}
        {step.kind === 'action' ? (
          <Select
            label="Action"
            data={actions.map((s) => ({ value: s.id, label: s.name }))}
            value={step.stageId}
            onChange={(v) => set({ stageId: v })}
            allowDeselect={false}
            required
          />
        ) : null}
        {viaDecide ? (
          <Group justify="space-between" wrap="nowrap" align="flex-start">
            <Text size="sm" c="dimmed">
              {viaDecide.name} is decided with Decide: it needs a show-cause notice and its reply period (Labour Act 2074 Sec 135).
            </Text>
            <Button size="xs" variant="default" onClick={() => onDecide(viaDecide.id)}>
              Continue with Decide
            </Button>
          </Group>
        ) : null}
        {step.kind === 'action' && !viaDecide ? (
          <Group grow>
            <DateField label="Effective from" value={step.effectiveFrom} onChange={(v) => set({ effectiveFrom: v })} required />
            <DateField
              label="Effective until"
              value={step.effectiveTo}
              onChange={(v) => set({ effectiveTo: v })}
              {...(step.effectiveFrom ? { minDate: step.effectiveFrom } : {})}
              required
            />
          </Group>
        ) : null}
        <Textarea
          label={close ? 'Decision and reasons' : 'Note'}
          description={close ? 'The employee reads this.' : 'Kept with HR.'}
          value={step.note}
          onChange={(e) => set({ note: e.currentTarget.value })}
          autosize
          minRows={3}
          maxLength={4000}
          required
        />
        {close ? (
          <Text size="xs" c="dimmed">
            Closing decides the case: {lastAction ? lastAction.stageName : 'no action'}. With second approval on, it waits for another HR
            user.
          </Text>
        ) : (
          <FileUpload purpose="career_event" label="Attach a file" value={step.file} onChange={(file) => set({ file })} />
        )}
        {step.kind === 'action' && !viaDecide && confirm ? (
          <Checkbox
            label={
              early
                ? `Take action before the reply deadline (${fmtAd(k.responseDue)}): the employee has already explained, for example in a hearing (Labour Act 2074 Sec 135)`
                : `A show-cause notice was served outside Empora, stating the facts and the possible punishment, and its ${act.responseDays} days to explain have passed (Labour Act 2074 Sec 135)`
            }
            checked={step.force}
            onChange={(e) => set({ force: e.currentTarget.checked })}
          />
        ) : null}
        <Group justify="flex-end">
          <Button size="xs" variant="default" onClick={() => setStep(null)}>
            Cancel
          </Button>
          <Button size="xs" loading={busy} disabled={!stepReady(step) || !!viaDecide} onClick={onSave}>
            {close ? 'Close case' : 'Record step'}
          </Button>
        </Group>
      </Stack>
    </Paper>
  );
}

/** One case for HR: the incident, the show-cause notice and response, the decision with its effect, and the warning letter. */
export function CaseDetail({ id, onChanged }) {
  const q = useQuery(() => relations.case(id), [id]);
  const stages = useQuery(() => relations.stages(), []);
  const [showCause, setShowCause] = useState(null);
  const [decide, setDecide] = useState(null);
  const [withdraw, setWithdraw] = useState(null);
  const [step, setStep] = useState(null);
  const [busy, setBusy] = useState(false);
  if (q.error) return <ErrorState title="Could not open this case" error={q.error} onRetry={() => void q.reload()} />;
  if (!q.data) return <LoadingState label="Opening the case" lines={4} />;
  const k = q.data.case;
  // The ladder (CH-18): the company's stage names and written levels, and the case's steps so far.
  const ladder = stages.data?.ladder ?? DEFAULT_LADDER;
  const steps = q.data.steps ?? [];
  // What the Labour Act asks of the case (Sec 135, 137), each value null while its rule is not in force on this server.
  const act = q.data.labour ?? {};
  const stage = stages.data?.stages.find((s) => s.id === decide?.stageId) ?? null;
  const decidedStage = stages.data?.stages.find((s) => s.id === k.stageId) ?? null;
  // `msg` is the toast text, or a function of the response (a decision may wait for a second HR user).
  const run = async (fn, msg) => {
    setBusy(true);
    try {
      const r = await fn();
      toast.ok(typeof msg === 'function' ? msg(r) : msg);
      await q.reload();
      onChanged?.();
      return true;
    } catch (e) {
      toast.err(e);
      return false;
    } finally {
      setBusy(false);
    }
  };
  // The template lookup runs inside `run`, so a failed fetch is shown like any other failure (audit 04 §13 A6).
  const issueLetter = async () => {
    const code = decidedStage?.letter_template_code ?? 'warning';
    await run(async () => {
      const tpl = (await documents.templates()).templates.find((t) => t.code === code);
      if (!tpl) throw new Error(`No "${code}" letter template. Add one under Employees, Documents & letters.`);
      const l = await documents.issue({
        templateId: tpl.id,
        employeeId: k.employeeId,
        purpose: `${CASE_CATEGORY_LABEL[k.category].toLowerCase()} (case D-${k.number})`,
        allowMissing: true,
      });
      await relations.linkLetter(k.id, l.id);
    }, 'Letter issued and linked to the case.');
  };
  const open = ['open', 'show_cause', 'responded'].includes(k.status);
  const waiting = k.pendingDecision ?? null;
  // HR confirms the employee had the Act's chance to explain where the case does not show it (Sec 135): an action with
  // no show-cause notice in Empora, or any decision before the reply deadline.
  const early = k.status === 'show_cause' && k.responseDue && k.responseDue >= todayNpt();
  const unnoticed = k.status === 'open' && !!decide?.stageId && act.responseDays != null;
  const confirmLabel = early
    ? act.responseDays != null && decide?.stageId
      ? `Decide before the reply deadline (${fmtAd(k.responseDue)}): the employee has already explained, for example in a hearing (Labour Act 2074 Sec 135)`
      : `Decide before the reply deadline (${fmtAd(k.responseDue)})`
    : `A show-cause notice was served outside Empora, stating the facts and the possible punishment, and its ${act.responseDays} days to explain have passed (Labour Act 2074 Sec 135)`;
  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <div>
          <Text size="xs" c="dimmed" ff="monospace">
            D-{k.number}
          </Text>
          {k.title ? <Text size="sm">{k.title}</Text> : null}
          <Text fw={600}>
            {k.employeeName}{' '}
            <Text span c="dimmed" size="sm">
              {k.empCode}
            </Text>
          </Text>
          <Text size="xs" c="dimmed">
            {CASE_CATEGORY_LABEL[k.category]}, incident on {fmtAd(k.incidentDate)}
          </Text>
        </div>
        <CaseStatusBadge status={k.status} />
      </Group>
      <Paper withBorder p="sm">
        <Text size="xs" c="dimmed" mb={4}>
          Incident (HR only)
        </Text>
        <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
          {k.incident}
        </Text>
        {k.reportedByName || k.notifyTo?.length || k.file ? (
          <Group gap="md" mt="xs">
            {k.reportedByName ? (
              <Text size="xs" c="dimmed">
                Reported by {k.reportedByName}
              </Text>
            ) : null}
            {k.notifyTo?.length ? (
              <Text size="xs" c="dimmed">
                {k.notifyTo.length === 1 ? '1 person' : `${k.notifyTo.length} people`} told
              </Text>
            ) : null}
            {k.file ? (
              <Anchor size="xs" href={relations.caseFileUrl(k.id, k.file.id)} target="_blank" rel="noopener">
                {k.file.filename}
              </Anchor>
            ) : null}
          </Group>
        ) : null}
      </Paper>
      {k.showCause ? (
        <Paper withBorder p="sm">
          <Text size="xs" c="dimmed" mb={4}>
            Show-cause notice, reply by {fmtAd(k.responseDue)}
          </Text>
          <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
            {k.showCause}
          </Text>
        </Paper>
      ) : null}
      {k.response ? (
        <Paper withBorder p="sm">
          <Text size="xs" c="dimmed" mb={4}>
            Employee's response, {relativeTime(k.respondedAt)}
            {k.responseDue && k.respondedAt && k.respondedAt.slice(0, 10) > k.responseDue ? ' (late)' : ''}
          </Text>
          <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
            {k.response}
          </Text>
        </Paper>
      ) : k.status === 'show_cause' ? (
        <Text size="sm" c="dimmed">
          Waiting for the employee to respond.
        </Text>
      ) : null}
      <LadderSteps caseId={k.id} rung={k.ladder} steps={steps} />
      {k.status === 'decided' || k.status === 'withdrawn' ? (
        <Paper withBorder p="sm">
          <Group gap="xs" mb={4}>
            <Text size="sm" fw={600}>
              {k.status === 'withdrawn' ? 'Withdrawn' : (k.stageName ?? 'No action')}
            </Text>
            {k.suspensionFrom ? (
              <StatusPill tone="warning">
                Suspended {fmtAd(k.suspensionFrom)} to {fmtAd(k.suspensionTo)}
              </StatusPill>
            ) : null}
            {k.exitId ? <StatusPill tone="danger">Exit recorded</StatusPill> : null}
          </Group>
          <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
            {k.decisionNote}
          </Text>
          {k.letterId ? (
            <Anchor size="sm" href={documents.letterUrl(k.letterId)} target="_blank" rel="noopener">
              Letter {k.letterRef}
            </Anchor>
          ) : k.status === 'decided' && k.stageId ? (
            <Button mt="xs" size="xs" variant="default" loading={busy} onClick={issueLetter}>
              Issue {decidedStage?.letter_template_code ? 'the' : 'a warning'} letter
            </Button>
          ) : null}
        </Paper>
      ) : null}

      {waiting ? (
        <PendingHrAction
          pending={waiting}
          title="Decision waiting for a second HR approval"
          onDone={async () => {
            await q.reload();
            onChanged?.();
          }}
        />
      ) : null}
      {open && act.decideBy ? (
        <Text size="xs" c="dimmed">
          Decide by {fmtAd(act.decideBy)}: within three months of opening the case (Labour Act 2074 Sec 137(2)).
        </Text>
      ) : null}
      {open ? (
        <Group gap="xs">
          {/* While a decision waits for a second HR user, only withdrawing the case (which ends that request) is open. */}
          {k.status === 'open' && !waiting ? (
            <Button
              size="xs"
              variant="default"
              onClick={() => setShowCause({ text: '', due: act.earliestResponseDue ?? addDays(todayNpt(), 7) })}
            >
              Send show-cause notice
            </Button>
          ) : null}
          {waiting ? null : (
            <Button
              size="xs"
              variant="default"
              onClick={() =>
                setStep(
                  stepForm(nextStep(k.ladder, steps, ladder.writtenLevels), { today: todayNpt(), steps, levels: ladder.writtenLevels }),
                )
              }
            >
              Add step
            </Button>
          )}
          {waiting ? null : (
            <Button size="xs" onClick={() => setDecide({ stageId: null, note: '', from: null, to: null, lwd: null, force: false })}>
              Decide
            </Button>
          )}
          <Button size="xs" variant="subtle" color="gray" onClick={() => setWithdraw('')}>
            Withdraw case
          </Button>
        </Group>
      ) : null}
      {showCause ? (
        <Paper withBorder p="sm">
          <Stack gap="xs">
            <Textarea
              label="Notice to the employee"
              description="State the facts of the incident and the punishment that may follow if it is proved, and ask them to explain (Labour Act 2074 Sec 135). They read this in self-service."
              value={showCause.text}
              onChange={(e) => setShowCause({ ...showCause, text: e.currentTarget.value })}
              autosize
              minRows={4}
              maxLength={8000}
            />
            <DateField
              label="Reply by"
              {...(act.responseDays != null
                ? { description: `At least ${act.responseDays} days from today, as the Labour Act gives (Sec 135).` }
                : {})}
              value={showCause.due}
              onChange={(v) => setShowCause({ ...showCause, due: v })}
              minDate={act.earliestResponseDue ?? todayNpt()}
              required
            />
            <Group justify="flex-end">
              <Button size="xs" variant="default" onClick={() => setShowCause(null)}>
                Cancel
              </Button>
              <Button
                size="xs"
                loading={busy}
                disabled={!showCause.text.trim() || !showCause.due}
                onClick={async () => {
                  if (
                    await run(
                      () => relations.showCause(k.id, { text: showCause.text.trim(), responseDue: showCause.due }),
                      'Notice sent to the employee.',
                    )
                  )
                    setShowCause(null);
                }}
              >
                Send notice
              </Button>
            </Group>
          </Stack>
        </Paper>
      ) : null}
      {decide ? (
        <Paper withBorder p="sm">
          <Stack gap="xs">
            <Select
              label="Action"
              placeholder="No action"
              clearable
              value={decide.stageId}
              onChange={(v) => setDecide({ ...decide, stageId: v })}
              data={(stages.data?.stages ?? [])
                .filter((s) => s.active && !BLOCK_EFFECTS.includes(s.effect))
                .map((s) => ({ value: s.id, label: s.name }))}
            />
            {stage?.effect === 'suspension' ? (
              <Group grow>
                <DateField label="Suspended from" value={decide.from} onChange={(v) => setDecide({ ...decide, from: v })} required />
                <DateField
                  label="Until"
                  value={decide.to}
                  onChange={(v) => setDecide({ ...decide, to: v })}
                  {...(decide.from ? { minDate: decide.from } : {})}
                  required
                />
              </Group>
            ) : null}
            {stage?.effect === 'termination' ? (
              <DateField
                label="Last working day"
                description="Starts the exit and clearance under Employees, Exits."
                value={decide.lwd}
                onChange={(v) => setDecide({ ...decide, lwd: v })}
                required
              />
            ) : null}
            <Textarea
              label="Decision and reasons"
              description="The employee reads this."
              value={decide.note}
              onChange={(e) => setDecide({ ...decide, note: e.currentTarget.value })}
              autosize
              minRows={3}
              maxLength={8000}
            />
            {early || unnoticed ? (
              <Checkbox
                label={confirmLabel}
                checked={decide.force}
                onChange={(e) => setDecide({ ...decide, force: e.currentTarget.checked })}
              />
            ) : null}
            <Group justify="flex-end">
              <Button size="xs" variant="default" onClick={() => setDecide(null)}>
                Cancel
              </Button>
              <Button
                size="xs"
                {...(stage?.effect === 'termination' ? { color: 'red' } : {})}
                loading={busy}
                disabled={!decide.note.trim()}
                onClick={async () => {
                  const ok = await run(
                    () =>
                      relations.decideCase(k.id, {
                        stageId: decide.stageId,
                        note: decide.note.trim(),
                        force: decide.force,
                        ...(decide.from ? { suspensionFrom: decide.from } : {}),
                        ...(decide.to ? { suspensionTo: decide.to } : {}),
                        ...(decide.lwd ? { lastWorkingDay: decide.lwd } : {}),
                      }),
                    (r) =>
                      r?.pending
                        ? 'Sent for a second HR approval. Nothing reaches the employee until another HR user approves it.'
                        : 'Decision recorded. The employee was told.',
                  );
                  if (ok) setDecide(null);
                }}
              >
                Record decision
              </Button>
            </Group>
          </Stack>
        </Paper>
      ) : null}
      {step ? (
        <StepForm
          k={k}
          act={act}
          ladder={ladder}
          steps={steps}
          stages={stages.data?.stages ?? []}
          step={step}
          setStep={setStep}
          busy={busy}
          onSave={async () => {
            const kind = step.kind;
            const ok = await run(
              () => relations.addStep(k.id, stepBody(step)),
              (r) =>
                r?.pending
                  ? 'Sent for a second HR approval. Nothing reaches the employee until another HR user approves it.'
                  : kind === 'close'
                    ? 'Case closed. The employee was told.'
                    : 'Step recorded.',
            );
            if (ok) setStep(null);
          }}
          onDecide={(stageId) => {
            setStep(null);
            setDecide({ stageId, note: step.note, from: null, to: null, lwd: null, force: false });
          }}
        />
      ) : null}
      {withdraw !== null ? (
        <Paper withBorder p="sm">
          <Stack gap="xs">
            <TextInput
              label="Why is the case withdrawn?"
              value={withdraw}
              onChange={(e) => setWithdraw(e.currentTarget.value)}
              maxLength={1000}
            />
            <Group justify="flex-end">
              <Button size="xs" variant="default" onClick={() => setWithdraw(null)}>
                Cancel
              </Button>
              <Button
                size="xs"
                loading={busy}
                disabled={!withdraw.trim()}
                onClick={async () => {
                  if (await run(() => relations.withdrawCase(k.id, withdraw.trim()), 'Case withdrawn.')) setWithdraw(null);
                }}
              >
                Withdraw case
              </Button>
            </Group>
          </Stack>
        </Paper>
      ) : null}
    </Stack>
  );
}

function StagesEditor({ opened, onClose }) {
  const q = useQuery(() => relations.stages(), [opened], { enabled: opened });
  const [rows, setRows] = useState(null);
  const [names, setNames] = useState(null);
  const [busy, setBusy] = useState(false);
  const list = rows ?? q.data?.stages ?? [];
  const set = (i, patch) => setRows(list.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  // RigoHR's Disciplinary Stages (CH-18): the four stages' names and the written warning levels.
  const ladder = names ?? q.data?.ladder ?? DEFAULT_LADDER;
  const setLadder = (patch) => setNames({ ...ladder, ...patch });
  const levels = ladder.writtenLevels;
  return (
    <Modal
      opened={opened}
      onClose={() => {
        setRows(null);
        setNames(null);
        onClose();
      }}
      title="Disciplinary stages"
      size="xl"
      centered
    >
      <Stack>
        <Text size="sm" fw={600}>
          Stages
        </Text>
        <Group grow>
          {['counselling', 'verbal', 'written', 'action'].map((key) => (
            <TextInput
              key={key}
              size="xs"
              label={`Stage ${['counselling', 'verbal', 'written', 'action'].indexOf(key) + 1}`}
              value={ladder.names[key] ?? ''}
              onChange={(e) => setLadder({ names: { ...ladder.names, [key]: e.currentTarget.value } })}
              maxLength={40}
            />
          ))}
        </Group>
        <Text size="sm" fw={600}>
          Written warning levels
        </Text>
        <Group gap="xs">
          {levels.map((l, i) => (
            <TextInput
              key={i}
              size="xs"
              w={130}
              aria-label={`Written warning level ${i + 1}`}
              value={l}
              onChange={(e) => setLadder({ writtenLevels: levels.map((x, j) => (j === i ? e.currentTarget.value : x)) })}
              maxLength={40}
              rightSection={
                levels.length > 1 ? (
                  <ActionIcon
                    size="sm"
                    variant="subtle"
                    color="gray"
                    aria-label={`Remove level ${l || i + 1}`}
                    onClick={() => setLadder({ writtenLevels: levels.filter((_, j) => j !== i) })}
                  >
                    <IconX size={12} />
                  </ActionIcon>
                ) : null
              }
            />
          ))}
          {levels.length < 9 ? (
            <Button
              size="xs"
              variant="subtle"
              leftSection={<IconPlus size={14} />}
              onClick={() => setLadder({ writtenLevels: [...levels, ''] })}
            >
              Add level
            </Button>
          ) : null}
        </Group>
        <Text size="sm" fw={600}>
          Action list
        </Text>
        <Text size="sm" c="dimmed">
          The actions HR can take, from least to most serious. Stop promotions and grade stop apply between two dates and block promotions
          or grade changes meanwhile; suspension asks for dates and goes on the career timeline; termination starts the exit.
        </Text>
        <DataTable
          rows={list.map((s, i) => ({ ...s, _i: i }))}
          rowKey={(s) => s.id || `new-${s._i}`}
          loading={q.loading}
          error={q.error}
          onRetry={() => void q.reload()}
          caption="Disciplinary stages"
          minWidth={640}
          emptyTitle="No stages yet"
          emptyHint="Add the actions HR can decide, from a warning to termination."
          columns={[
            {
              key: 'name',
              header: 'Name',
              render: (s) => (
                <TextInput
                  size="xs"
                  aria-label={`Name of stage ${s._i + 1}`}
                  value={s.name}
                  onChange={(e) => set(s._i, { name: e.currentTarget.value })}
                />
              ),
            },
            {
              key: 'severity',
              header: 'Severity',
              render: (s) => (
                <NumberInput
                  size="xs"
                  w={70}
                  min={1}
                  max={9}
                  aria-label={`Severity of ${s.name || `stage ${s._i + 1}`}`}
                  value={s.severity}
                  onChange={(v) => set(s._i, { severity: Number(v) || 1 })}
                />
              ),
            },
            {
              key: 'effect',
              header: 'Effect',
              render: (s) => (
                <Select
                  size="xs"
                  w={140}
                  aria-label={`Effect of ${s.name || `stage ${s._i + 1}`}`}
                  value={s.effect}
                  allowDeselect={false}
                  onChange={(v) => set(s._i, { effect: v })}
                  data={EFFECTS}
                />
              ),
            },
            {
              key: 'letter',
              header: 'Letter template code',
              render: (s) => (
                <TextInput
                  size="xs"
                  w={130}
                  aria-label={`Letter template code of ${s.name || `stage ${s._i + 1}`}`}
                  value={s.letter_template_code ?? ''}
                  onChange={(e) => set(s._i, { letter_template_code: e.currentTarget.value || null })}
                />
              ),
            },
            {
              key: 'active',
              header: 'Active',
              render: (s) => (
                <Checkbox
                  aria-label={`${s.name || `Stage ${s._i + 1}`} is in use`}
                  checked={s.active}
                  onChange={(e) => set(s._i, { active: e.currentTarget.checked })}
                />
              ),
            },
          ]}
        />
        <Group justify="space-between">
          <Button
            size="xs"
            variant="subtle"
            leftSection={<IconPlus size={14} />}
            onClick={() =>
              setRows([
                ...list,
                {
                  id: '',
                  code: `stage_${list.length + 1}`,
                  name: 'New stage',
                  severity: 3,
                  effect: 'none',
                  letter_template_code: null,
                  sort: list.length,
                  active: true,
                },
              ])
            }
          >
            Add stage
          </Button>
          <Button
            loading={busy}
            disabled={!rows && !names}
            onClick={async () => {
              setBusy(true);
              try {
                await relations.saveStages(
                  list.map((s) => ({
                    ...(s.id ? { id: s.id } : {}),
                    code: s.code,
                    name: s.name.trim(),
                    severity: s.severity,
                    effect: s.effect,
                    letterTemplateCode: s.letter_template_code,
                    active: s.active,
                  })),
                  ladderBody(ladder),
                );
                toast.ok('Stages saved.');
                setRows(null);
                setNames(null);
                await q.reload();
                onClose();
              } catch (e) {
                toast.err(e);
              } finally {
                setBusy(false);
              }
            }}
          >
            Save
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** HR: disciplinary cases from incident to decision, with show-cause notices the employee answers in self-service. */
export default function DisciplinaryPage() {
  const [f, setFilters] = useUrlFilters({ tab: 'open', from: '', to: '', employeeId: '', title: '', level: '', designation: '' });
  const query = caseQuery(f);
  const key = JSON.stringify(query);
  const q = useQuery(() => relations.cases(query), [key]);
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState(false);
  const [openId, setOpenId] = useState(null);
  // Typed filters wait for a pause before they reach the address and the list.
  const [typed, setTyped] = useState({ title: f.title, level: f.level, designation: f.designation });
  useEffect(() => {
    const t = setTimeout(() => {
      const next = { title: typed.title.trim(), level: typed.level.trim(), designation: typed.designation.trim() };
      if (next.title !== f.title || next.level !== f.level || next.designation !== f.designation) setFilters(next);
    }, 300);
    return () => clearTimeout(t);
  }, [typed]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Stack gap="lg">
      <PageHeader
        title="Disciplinary"
        subtitle="Open a case, ask the employee to explain, then decide. Cases are HR only; the employee sees a case once you send a notice or decide."
        actions={
          <>
            <Button variant="default" leftSection={<IconSettings size={16} stroke={1.6} />} onClick={() => setEditing(true)}>
              Stages
            </Button>
            <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setCreating(true)}>
              Open case
            </Button>
          </>
        }
      />
      <ScrollArea type="auto" offsetScrollbars>
        <SegmentedControl
          value={query.ladder}
          onChange={(v) => setFilters({ tab: v })}
          aria-label="Stage of the case"
          data={tabData(q.data?.counts)}
        />
      </ScrollArea>
      <Group gap="sm" align="flex-end" wrap="wrap">
        <DateField label="Registered from" value={f.from || null} onChange={(v) => setFilters({ from: v ?? '' })} w={170} />
        <DateField label="To" value={f.to || null} onChange={(v) => setFilters({ to: v ?? '' })} w={170} />
        <EmployeePicker
          label="Employee"
          status="all"
          w={240}
          value={f.employeeId || null}
          onChange={(v) => setFilters({ employeeId: v ?? '' })}
        />
        <TextInput label="Case title" w={180} value={typed.title} onChange={(e) => setTyped({ ...typed, title: e.currentTarget.value })} />
        <TextInput label="Level" w={120} value={typed.level} onChange={(e) => setTyped({ ...typed, level: e.currentTarget.value })} />
        <TextInput
          label="Job title"
          w={160}
          value={typed.designation}
          onChange={(e) => setTyped({ ...typed, designation: e.currentTarget.value })}
        />
      </Group>
      <DataTable
        rows={q.data?.cases ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        onRowClick={(r) => setOpenId(r.id)}
        rowLabel={(r) => `Open case D-${r.number} of ${r.employeeName}`}
        emptyTitle="No disciplinary cases here"
        emptyHint="Open a case when an incident needs a formal response."
        columns={[
          {
            key: 'n',
            header: 'Case',
            render: (r) => (
              <>
                <Text size="sm" ff="monospace">
                  D-{r.number}
                </Text>
                <Text size="xs" c="dimmed">
                  {r.title || CASE_CATEGORY_LABEL[r.category]}
                </Text>
              </>
            ),
          },
          {
            key: 'e',
            header: 'Employee',
            render: (r) => (
              <>
                <Text size="sm">{r.employeeName}</Text>
                <Text size="xs" c="dimmed">
                  {r.empCode}
                </Text>
              </>
            ),
          },
          { key: 'l', header: 'Level', render: (r) => r.jobLevel ?? '' },
          { key: 'p', header: 'Position', render: (r) => r.designation ?? '' },
          { key: 'r', header: 'Registered on', render: (r) => fmtAd(r.registeredOn) },
          { key: 'st', header: 'Stage', render: (r) => LADDER_LABEL[r.ladder] ?? '' },
          { key: 's', header: 'Status', render: (r) => <CaseStatusBadge status={r.status} /> },
          {
            key: 'o',
            header: 'Action',
            render: (r) =>
              r.pendingDecision ? (
                <StatusPill tone="warning">Decision awaiting approval</StatusPill>
              ) : (
                (r.stageName ?? (r.status === 'decided' ? 'No action' : ''))
              ),
          },
        ]}
      />
      <OpenCase
        opened={creating}
        onClose={() => setCreating(false)}
        onCreated={(id) => {
          setCreating(false);
          void q.reload();
          setOpenId(id);
        }}
      />
      <StagesEditor opened={editing} onClose={() => setEditing(false)} />
      <Drawer opened={!!openId} onClose={() => setOpenId(null)} position="right" size="lg" title={<Text fw={600}>Disciplinary case</Text>}>
        {openId ? (
          <CaseDetail
            id={openId}
            onChanged={() => {
              void q.reload();
            }}
          />
        ) : null}
      </Drawer>
    </Stack>
  );
}

export { OpenCase };
