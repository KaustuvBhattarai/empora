import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Group,
  Menu,
  Modal,
  Paper,
  SegmentedControl,
  Select,
  SimpleGrid,
  Skeleton,
  Stack,
  Switch,
  Table,
  Text,
  TagsInput,
  Textarea,
  TextInput,
  useMatches,
} from '@mantine/core';
import { useDebouncedValue, useLocalStorage } from '@mantine/hooks';
import { Drawer } from '@/components/Panel';
import { IconAlertTriangle, IconDots, IconFilterOff, IconPlus, IconSearch, IconTrash } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { EXIT_KIND_LABEL, lifecycle } from '../../api/lifecycle';
import { people } from '../../api/people';
import { ApprovalChainPreview } from '../../components/ApprovalChainPreview';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { ExpandableText } from '../../components/ExpandableText';
import { ErrorState, LoadingState } from '../../components/feedback';
import { Field, StatStrip } from '../../components/Kpi';
import { PageHeader, SectionTitle } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { reasonTexts } from '../../lib/careerEvents';
import { exitCsvName, exitFiltered, exitListParams, EXIT_TABS, exitTab, PAY_PERIODS, periodStatus, tabLabel } from '../../lib/exitList';
import { addDays, fmtAd, plural, todayNpt } from '../../lib/format';
import { canRehire, rehireStatus } from '../../lib/rehire';
import { flagChanges, payStatus, SEPARATION_FLAGS, settlementStatus } from '../../lib/separation';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { TaskRow } from './CaseDrawer';
import { progressCell } from './OnboardingPage';
import { RehireDrawer } from './RehireDrawer';
import { SettlementReview } from './SettlementReview';
import { TemplatesPanel } from './TemplatesPanel';

const ICON = { size: 16, stroke: 1.6 };
const STATUS = {
  pending: { label: 'Awaiting approval', tone: 'warning' },
  accepted: { label: 'Serving notice', tone: 'info' },
  completed: { label: 'Left', tone: 'neutral' },
  rejected: { label: 'Not accepted', tone: 'neutral' },
  withdrawn: { label: 'Withdrawn', tone: 'neutral' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
};
export const exitStatusBadge = (s) => <StatusPill tone={STATUS[s]?.tone}>{STATUS[s]?.label ?? s}</StatusPill>;
const lwdOf = (x) => x.accepted_lwd ?? x.proposed_lwd;
const NEW_EXIT = {
  employeeId: null,
  kind: 'resignation',
  lwd: null,
  voluntary: true,
  reasonCategory: null,
  reason: '',
  doNotProcessPay: false,
  withoutSettlement: false,
  flagsNote: '',
};

/** The list's filters in the URL (audit 03 §4): the tab (`status`), the stage a count above the list opens (`filter`),
 * RigoHR's filters (EV-10) and the page. */
// `record` (an employee id) opens "Record an exit" for that person: the employee page's edit form links here.
const EXIT_FILTERS = {
  tab: 'exits',
  status: 'open',
  filter: '',
  record: '',
  search: '',
  lwdFrom: '',
  lwdTo: '',
  when: '',
  branchId: '',
  orgUnitId: '',
  level: '',
  page: 1,
};
/** RigoHR's separation flags on the exit: switches while it is open, words once it is done. */
function FlagsPanel({ x, open, onSave }) {
  const [v, setV] = useState({});
  useEffect(() => {
    setV({ doNotProcessPay: x.do_not_process_pay, withoutSettlement: x.without_settlement, flagsNote: x.flags_note ?? '' });
  }, [x.id, x.do_not_process_pay, x.without_settlement, x.flags_note]);
  const changes = flagChanges(x, v);
  return (
    <Paper withBorder p="md">
      <Text fw={600} size="sm" mb="xs">
        Pay and settlement
      </Text>
      {open ? (
        <Stack gap="sm">
          {SEPARATION_FLAGS.map((f) => (
            <Switch
              key={f.key}
              label={f.label}
              description={f.help}
              checked={!!v[f.key]}
              onChange={(e) => setV({ ...v, [f.key]: e.currentTarget.checked })}
            />
          ))}
          <TextInput
            label="Note"
            placeholder="Why, for the record"
            value={v.flagsNote ?? ''}
            onChange={(e) => setV({ ...v, flagsNote: e.currentTarget.value })}
            maxLength={500}
          />
          <Group justify="flex-end">
            <Button variant="default" disabled={!Object.keys(changes).length} onClick={() => onSave(changes)}>
              Save
            </Button>
          </Group>
        </Stack>
      ) : (
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <Field label="Pay">
            <StatusPill tone={payStatus(x).tone}>{payStatus(x).label}</StatusPill>
          </Field>
          <Field label="Settlement processing">
            <StatusPill tone={settlementStatus(x).tone}>{settlementStatus(x).label}</StatusPill>
          </Field>
          {x.flags_note ? <Field label="Note">{x.flags_note}</Field> : null}
        </SimpleGrid>
      )}
    </Paper>
  );
}

function ExitDrawer({ exitId, onClose, onChanged, onRehire }) {
  const q = useQuery(() => (exitId ? lifecycle.exit(exitId) : Promise.resolve(null)), [exitId]);
  const x = q.data?.exit;
  const c = useQuery(() => (x?.case_id ? lifecycle.case(x.case_id) : Promise.resolve(null)), [x?.case_id]);
  const iv = useQuery(() => (x?.interview_done ? lifecycle.interview(x.id) : Promise.resolve(null)), [x?.id, x?.interview_done]);
  const [lwd, setLwd] = useState(null);
  const [cancel, setCancel] = useState(false);
  const [reason, setReason] = useState('');
  const [force, setForce] = useState(false);
  useEffect(() => {
    setLwd(x ? lwdOf(x) : null);
  }, [x?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const reload = async () => {
    await Promise.all([q.reload(), c.reload()]);
    onChanged();
  };
  const act = async (fn, ok) => {
    try {
      await fn();
      toast.ok(ok);
      await reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const s = q.data?.settlement;
  const b = q.data?.blockers;
  const open = x && ['pending', 'accepted'].includes(x.status);
  const past = x ? lwdOf(x) <= todayNpt() : false;
  return (
    <Drawer
      opened={!!exitId}
      onClose={onClose}
      size="xl"
      title={
        x ? (
          <div>
            <Text fw={600}>{x.name_en}</Text>
            <Text size="xs" c="dimmed">
              {EXIT_KIND_LABEL[x.kind]}, {x.voluntary ? 'voluntary' : 'involuntary'}
            </Text>
          </div>
        ) : (
          'Exit'
        )
      }
    >
      {x ? (
        <Stack gap="lg">
          <Group gap="xs">
            {exitStatusBadge(x.status)}
            {rehireStatus(x) ? <StatusPill tone={rehireStatus(x).tone}>{rehireStatus(x).label}</StatusPill> : null}
            {x.reason_category ? (
              <Badge variant="outline" color="gray">
                {x.reason_category}
              </Badge>
            ) : null}
          </Group>
          <SimpleGrid cols={{ base: 2, sm: 3 }}>
            <Field label="Submitted">{fmtAd(x.submitted_on)}</Field>
            <Field label="Last working day">{fmtAd(lwdOf(x))}</Field>
            <Field label="Joined">{fmtAd(x.join_date)}</Field>
            {x.notice_days ? (
              <Field label="Notice">
                {x.notice_days} {x.notice_days === 1 ? 'day' : 'days'}
                {x.notice_short_days ? `, ${x.notice_short_days} short` : ', given in full'}
              </Field>
            ) : null}
            {x.accept_by ? <Field label="Answer the resignation by">{fmtAd(x.accept_by)}</Field> : null}
            {x.rehired_on ? <Field label="Rehired">{fmtAd(x.rehired_on)}</Field> : null}
          </SimpleGrid>
          {canRehire(x) ? (
            <Group justify="flex-end">
              <Button variant="default" onClick={() => onRehire(x)}>
                Rehire
              </Button>
            </Group>
          ) : null}
          {x.accept_by && x.accept_by < todayNpt() ? (
            <Text size="sm" c="red">
              Not answered within the Labour Act's time, so it counts as accepted since {fmtAd(addDays(x.accept_by, 1))} (Sec 141(3)). If
              the last working day has passed, accept it with the real last day, or cancel it if they kept working (141(5)).
            </Text>
          ) : null}
          {x.reason ? (
            <ExpandableText size="sm" c="dimmed" lines={4}>
              “{x.reason}”
            </ExpandableText>
          ) : null}
          {open ? (
            <Group align="flex-end" gap="sm">
              <DateField label="Change last working day" value={lwd} onChange={setLwd} />
              <Button
                variant="default"
                disabled={!lwd || lwd === lwdOf(x)}
                onClick={() => lwd && act(() => lifecycle.updateExit(x.id, { lastWorkingDay: lwd }), 'Last working day changed.')}
              >
                Save
              </Button>
            </Group>
          ) : null}

          <FlagsPanel x={x} open={open} onSave={(b) => act(() => lifecycle.updateExit(x.id, b), 'Saved.')} />

          {s && s.required !== false ? <SettlementReview exitId={x.id} status={s} onChanged={onChanged} /> : null}

          <div>
            <SectionTitle
              hint={
                b && (b.openTasks || b.assetsHeld)
                  ? `${b.openTasks} open, ${b.assetsHeld} ${b.assetsHeld === 1 ? 'asset' : 'assets'} not returned`
                  : 'Everything is cleared.'
              }
            >
              Clearance
            </SectionTitle>
            {b?.assetsHeld ? (
              <Alert color="orange" variant="light" icon={<IconAlertTriangle {...ICON} />} mb="sm">
                Still holds {b.assetsHeld} company {b.assetsHeld === 1 ? 'asset' : 'assets'}. Record the return under Onboarding, Assets (or
                mark it lost).
              </Alert>
            ) : null}
            {c.data?.tasks.length ? (
              <Paper withBorder p="md">
                <Stack gap="md">
                  {c.data.tasks.map((t) => (
                    <TaskRow key={t.id} task={t} onChanged={reload} canSkip={c.data?.case.status === 'active'} />
                  ))}
                </Stack>
              </Paper>
            ) : (
              <Text size="sm" c="dimmed">
                {x.status === 'pending' ? 'The clearance checklist starts once the resignation is accepted.' : 'No clearance checklist.'}
              </Text>
            )}
          </div>

          <div>
            <SectionTitle hint="Confidential: only HR can read it.">Exit interview</SectionTitle>
            {iv.data?.interview ? (
              <Paper withBorder p="md">
                <Stack gap="sm">
                  <Text size="xs" c="dimmed">
                    {iv.data.interview.byEmployee ? 'Filled in by the employee' : `Recorded by ${iv.data.interview.recordedBy}`},{' '}
                    {fmtAd(iv.data.interview.createdAt.slice(0, 10))}
                  </Text>
                  {iv.data.interview.answers.map((a) => (
                    <div key={a.questionId}>
                      <Text size="sm" fw={500}>
                        {a.question}
                      </Text>
                      <Text size="sm" c="dimmed">
                        {a.kind === 'rating' ? `${a.answer} of 5` : String(a.answer)}
                      </Text>
                    </div>
                  ))}
                </Stack>
              </Paper>
            ) : (
              <InterviewForm exitId={x.id} onDone={reload} />
            )}
          </div>

          {open ? (
            <Group justify="space-between" wrap="wrap">
              <Button variant="subtle" color="red" onClick={() => setCancel(true)}>
                Cancel this exit
              </Button>
              {x.status === 'accepted' ? (
                <Group gap="sm">
                  {b?.openTasks ? (
                    <Switch label="Skip open tasks" checked={force} onChange={(e) => setForce(e.currentTarget.checked)} />
                  ) : null}
                  <Button
                    disabled={!past || !!b?.assetsHeld || (!!b?.openTasks && !force)}
                    onClick={() => act(() => lifecycle.completeExit(x.id, force), 'Exit completed.')}
                  >
                    {past ? 'Complete exit' : `Complete after ${fmtAd(lwdOf(x))}`}
                  </Button>
                </Group>
              ) : null}
            </Group>
          ) : null}
          <Modal opened={cancel} onClose={() => setCancel(false)} title="Cancel this exit" centered>
            <Stack>
              <Text size="sm" c="dimmed">
                The employee stays on. Their exit date is cleared and the clearance checklist closes.
              </Text>
              <Textarea label="Reason" value={reason} onChange={(e) => setReason(e.currentTarget.value)} autosize minRows={2} />
              <Group justify="flex-end">
                <Button variant="default" onClick={() => setCancel(false)}>
                  Back
                </Button>
                <Button
                  color="red"
                  disabled={reason.trim().length < 3}
                  onClick={async () => {
                    await act(() => lifecycle.cancelExit(x.id, reason.trim()), 'Exit cancelled.');
                    setCancel(false);
                  }}
                >
                  Cancel exit
                </Button>
              </Group>
            </Stack>
          </Modal>
        </Stack>
      ) : q.error ? (
        <ErrorState title="Could not open this exit" error={q.error} onRetry={() => void q.reload()} />
      ) : (
        <LoadingState label="Opening the exit" />
      )}
    </Drawer>
  );
}

/** The exit interview questionnaire, filled in by the leaver or by HR on their behalf. */
export function InterviewForm({ exitId, onDone }) {
  const q = useQuery(() => lifecycle.questions(), []);
  const [answers, setAnswers] = useState({});
  const [busy, setBusy] = useState(false);
  const qs = (q.data?.questions ?? []).filter((x) => x.active);
  const submit = async () => {
    setBusy(true);
    try {
      await lifecycle.submitInterview(
        exitId,
        Object.entries(answers)
          .filter(([, v]) => v !== '')
          .map(([questionId, answer]) => ({ questionId, answer })),
      );
      toast.ok('Thank you. Your answers were saved.');
      onDone();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  if (q.loading && !q.data) return <LoadingState label="Loading the questions" lines={2} />;
  if (q.error) return <ErrorState compact title="Could not load the questions" error={q.error} onRetry={() => void q.reload()} />;
  if (!qs.length)
    return (
      <Text size="sm" c="dimmed">
        No questions set up.
      </Text>
    );
  return (
    <Paper withBorder p="md">
      <Stack gap="md">
        {qs.map((x) =>
          x.kind === 'text' ? (
            <Textarea
              key={x.id}
              label={x.question}
              value={String(answers[x.id] ?? '')}
              onChange={(e) => setAnswers({ ...answers, [x.id]: e.currentTarget.value })}
              autosize
              minRows={2}
            />
          ) : x.kind === 'rating' ? (
            <div key={x.id}>
              <Text size="sm" fw={500} mb={4}>
                {x.question}
              </Text>
              <SegmentedControl
                value={String(answers[x.id] ?? '')}
                onChange={(v) => setAnswers({ ...answers, [x.id]: Number(v) })}
                data={['1', '2', '3', '4', '5']}
              />
            </div>
          ) : (
            <Select
              key={x.id}
              label={x.question}
              value={answers[x.id] ?? null}
              onChange={(v) => setAnswers({ ...answers, [x.id]: v ?? '' })}
              data={x.options}
            />
          ),
        )}
        <Group justify="flex-end">
          <Button loading={busy} disabled={!Object.values(answers).some((v) => v !== '')} onClick={submit}>
            Save answers
          </Button>
        </Group>
      </Stack>
    </Paper>
  );
}

function QuestionsEditor() {
  const q = useQuery(() => lifecycle.questions(), []);
  const [rows, setRows] = useState([]);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (q.data) setRows(q.data.questions.map(({ sort: _s, ...r }) => r));
  }, [q.data]);
  const set = (i, patch) => setRows((r) => r.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const save = async () => {
    setBusy(true);
    try {
      await lifecycle.saveQuestions(
        rows
          .filter((r) => r.question.trim())
          .map((r) => ({ ...(r.id ? { id: r.id } : {}), question: r.question.trim(), kind: r.kind, options: r.options, active: r.active })),
      );
      toast.ok('Questions saved.');
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="md" maw={760}>
      <SectionTitle hint="Answers are encrypted and only HR can read them. Removing a question switches it off; old answers keep it.">
        Exit interview questions
      </SectionTitle>
      {q.loading && !q.data ? <LoadingState label="Loading the questions" lines={3} /> : null}
      {q.error ? <ErrorState title="Could not load the questions" error={q.error} onRetry={() => void q.reload()} /> : null}
      {rows.map((r, i) => (
        <Paper key={r.id ?? `new-${i}`} withBorder p="sm">
          <Group align="flex-end" gap="xs" wrap="nowrap">
            <TextInput
              label={`Question ${i + 1}`}
              value={r.question}
              onChange={(e) => set(i, { question: e.currentTarget.value })}
              style={{ flex: 1 }}
            />
            <Select
              label="Answer"
              w={130}
              value={r.kind}
              allowDeselect={false}
              onChange={(v) => v && set(i, { kind: v })}
              data={[
                { value: 'text', label: 'Text' },
                { value: 'rating', label: 'Rating 1–5' },
                { value: 'choice', label: 'Choice' },
              ]}
            />
            <Switch label="On" mb={8} checked={r.active} onChange={(e) => set(i, { active: e.currentTarget.checked })} />
            {!r.id ? (
              <ActionIcon variant="subtle" color="red" mb={4} onClick={() => setRows(rows.filter((_, j) => j !== i))} aria-label="Remove">
                <IconTrash {...ICON} />
              </ActionIcon>
            ) : null}
          </Group>
          {r.kind === 'choice' ? (
            <TagsInput
              mt="xs"
              label="Options"
              description="Press Enter after each option."
              value={r.options}
              onChange={(v) => set(i, { options: v })}
            />
          ) : null}
        </Paper>
      ))}
      <Group justify="space-between">
        <Button
          variant="subtle"
          leftSection={<IconPlus {...ICON} />}
          onClick={() => setRows([...rows, { question: '', kind: 'text', options: [], active: true }])}
        >
          Add question
        </Button>
        <Button loading={busy} onClick={save}>
          Save questions
        </Button>
      </Group>
    </Stack>
  );
}

/** RigoHR's Set Separation comparison (EV-10): join date, age, service and pay period, today and on the chosen day. */
function ExitFacts({ employeeId, lwd }) {
  const q = useQuery(() => (employeeId ? lifecycle.exitFacts(employeeId, lwd ?? undefined) : Promise.resolve(null)), [employeeId, lwd]);
  if (!employeeId || q.error) return null;
  if (!q.data) return <Skeleton h={120} radius="md" />;
  const { today, on, joinDate } = q.data;
  const years = (n) => (n === null || n === undefined ? '—' : `${n} ${n === 1 ? 'year' : 'years'}`);
  const rows = [
    ['Join date', joinDate ? fmtAd(joinDate) : '—', joinDate ? fmtAd(joinDate) : '—'],
    ['Age', years(today.age), on ? years(on.age) : '—'],
    ['Service period', today.service ?? '—', on ? (on.service ?? '—') : '—'],
    ['Pay period', today.payPeriod ?? '—', on ? (on.payPeriod ?? '—') : '—'],
  ];
  return (
    <Table withTableBorder fz="sm" aria-label="The employee today and on the last working day">
      <Table.Thead>
        <Table.Tr>
          <Table.Th>Description</Table.Th>
          <Table.Th>Today</Table.Th>
          <Table.Th>On the last working day</Table.Th>
        </Table.Tr>
      </Table.Thead>
      <Table.Tbody>
        {rows.map(([label, a, b]) => (
          <Table.Tr key={label}>
            <Table.Td>{label}</Table.Td>
            <Table.Td className="num">{a}</Table.Td>
            <Table.Td className="num">{b}</Table.Td>
          </Table.Tr>
        ))}
      </Table.Tbody>
    </Table>
  );
}

const PAGE_SIZES = [25, 50, 100];
const NO_FILTERS = { search: '', lwdFrom: '', lwdTo: '', when: '', branchId: '', orgUnitId: '', level: '', filter: '' };

function ExitsList() {
  const [raw, setUrl] = useUrlFilters(EXIT_FILTERS);
  const tab = exitTab(raw.status);
  const f = { ...raw, status: tab };
  // A new filter starts again at the first page.
  const setF = (patch) => setUrl({ page: 1, ...patch });
  const [pageSize, setPageSize] = useLocalStorage({ key: 'hj-exits-page-size', defaultValue: 50 });
  const size = PAGE_SIZES.includes(Number(pageSize)) ? Number(pageSize) : 50;
  const [search] = useDebouncedValue(f.search.trim(), 250);
  const params = exitListParams(f, search, size);
  const q = useQuery(() => lifecycle.exits(params), [JSON.stringify(params)]);
  const structure = useQuery(() => people.structure(), []);
  const tabsOrientation = useMatches({ base: 'vertical', sm: 'horizontal' });
  const stage = params.stage ?? '';
  const [openId, setOpenId] = useState(null);
  const [rehire, setRehire] = useState(null);
  const [rec, setRec] = useState(null);
  const [confirmRec, setConfirmRec] = useState(false);
  // The separation reasons of the events and reasons catalogue (AD-13): with any, one must be chosen; else it is typed.
  const exitReasons = useQuery(() => people.eventReasons({ kind: 'separation' }), [], { enabled: !!rec });
  const reasonChoices = reasonTexts(exitReasons.data?.reasons);
  useEffect(() => {
    if (!f.record) return;
    setRec({ ...NEW_EXIT, employeeId: f.record });
    setUrl({ record: '' });
  }, [f.record]); // eslint-disable-line react-hooks/exhaustive-deps
  const rows = q.data?.exits ?? [];
  const total = q.data?.total ?? rows.length;
  const count = (k) => q.data?.stages?.[k] ?? 0;
  const toggle = (k) => setF({ filter: stage === k ? '' : k });
  const filtered = exitFiltered(f);
  const branches = structure.data?.branches ?? [];
  const units = structure.data?.units ?? [];
  const showRehire = tab === 'left' || tab === 'rehired';
  const save = async () => {
    if (!rec?.employeeId || !rec.lwd) return;
    try {
      const r = await lifecycle.recordExit({
        employeeId: rec.employeeId,
        kind: rec.kind,
        lastWorkingDay: rec.lwd,
        voluntary: rec.voluntary,
        reasonCategory: rec.reasonCategory,
        reason: rec.reason || null,
        doNotProcessPay: rec.doNotProcessPay,
        withoutSettlement: rec.withoutSettlement,
        flagsNote: rec.flagsNote.trim() || null,
      });
      setRec(null);
      if (r.pending) {
        // Maker-checker: the exit (and its clearance) starts once another HR user approves it in Approvals.
        toast.ok('Sent for a second HR approval. The exit and clearance start once another HR user approves it.');
        return;
      }
      toast.ok('Exit recorded and clearance started.');
      await q.reload();
      setOpenId(r.id);
    } catch (e) {
      toast.err(e);
    }
  };
  const columns = [
    {
      key: 'name',
      minWidth: 150,
      header: 'Employee',
      render: (r) => (
        <div>
          <Text size="sm" fw={500}>
            {r.name_en}
          </Text>
          <Text size="xs" c="dimmed">
            {r.emp_code}
          </Text>
        </div>
      ),
    },
    {
      key: 'place',
      defaultHidden: true,
      minWidth: 150,
      header: 'Place',
      render: (r) => (
        <div>
          <Text size="sm">{r.branch_name ?? '—'}</Text>
          {r.unit_name ? (
            <Text size="xs" c="dimmed">
              {r.unit_name}
            </Text>
          ) : null}
        </div>
      ),
    },
    {
      key: 'job',
      defaultHidden: true,
      minWidth: 150,
      header: 'Job title',
      render: (r) => (
        <div>
          <Text size="sm">{r.designation ?? '—'}</Text>
          {r.job_level ? (
            <Text size="xs" c="dimmed">
              {r.job_level}
            </Text>
          ) : null}
        </div>
      ),
    },
    { key: 'job_status', header: 'Job status', defaultHidden: true, minWidth: 120, render: (r) => r.job_status ?? '—' },
    {
      key: 'kind',
      minWidth: 120,
      header: 'Type',
      render: (r) => (
        <div>
          <Text size="sm">{EXIT_KIND_LABEL[r.kind]}</Text>
          <Text size="xs" c="dimmed">
            {r.reason_category ?? (r.voluntary ? 'Voluntary' : 'Involuntary')}
          </Text>
        </div>
      ),
    },
    {
      key: 'lwd',
      minWidth: 130,
      header: 'Last working day',
      render: (r) => (
        <div>
          <Group gap={6} wrap="wrap">
            <span className="num" style={{ whiteSpace: 'nowrap' }}>
              {fmtAd(lwdOf(r))}
            </span>
            {periodStatus(r.period) ? (
              <StatusPill tone={periodStatus(r.period).tone} size="sm">
                {periodStatus(r.period).label}
              </StatusPill>
            ) : null}
          </Group>
          {r.notice_short_days ? (
            <Text size="xs" c="orange">
              Notice {r.notice_short_days} {r.notice_short_days === 1 ? 'day' : 'days'} short of {r.notice_days}
            </Text>
          ) : null}
        </div>
      ),
    },
    { key: 'pay_month', header: 'Pay month', defaultHidden: true, nowrap: true, render: (r) => r.pay_month ?? '—' },
    {
      key: 'service',
      defaultHidden: true,
      nowrap: true,
      header: 'Service',
      render: (r) => (
        <div>
          <Text size="sm" className="num">
            {r.service ?? '—'}
          </Text>
          {r.join_date ? (
            <Text size="xs" c="dimmed">
              Joined {fmtAd(r.join_date)}
            </Text>
          ) : null}
        </div>
      ),
    },
    {
      key: 'age',
      defaultHidden: true,
      nowrap: true,
      header: 'Age',
      render: (r) => (
        <div>
          <Text size="sm" className="num">
            {r.age ?? '—'}
          </Text>
          {r.dob ? (
            <Text size="xs" c="dimmed">
              {fmtAd(r.dob)}
            </Text>
          ) : null}
        </div>
      ),
    },
    {
      key: 'requested',
      header: 'Requested on',
      defaultHidden: true,
      nowrap: true,
      render: (r) => <span className="num">{fmtAd(r.submitted_on)}</span>,
    },
    {
      key: 'status',
      minWidth: 150,
      header: 'Status',
      render: (r) => (
        <div>
          {exitStatusBadge(r.status)}
          {r.accept_by ? (
            <Text size="xs" c={r.accept_by < todayNpt() ? 'red' : 'dimmed'}>
              {r.accept_by < todayNpt() ? 'Accepted by law since ' : 'Answer by '}
              {fmtAd(r.accept_by < todayNpt() ? addDays(r.accept_by, 1) : r.accept_by)}
            </Text>
          ) : null}
        </div>
      ),
    },
    {
      key: 'settlement',
      nowrap: true,
      header: 'Settlement',
      render: (r) => <StatusPill tone={settlementStatus(r).tone}>{settlementStatus(r).label}</StatusPill>,
    },
    { key: 'pay', header: 'Pay', nowrap: true, render: (r) => <StatusPill tone={payStatus(r).tone}>{payStatus(r).label}</StatusPill> },
    {
      key: 'clear',
      minWidth: 110,
      header: 'Clearance',
      render: (r) =>
        r.tasks_total ? (
          progressCell(r.tasks_done, r.tasks_total)
        ) : (
          <Text size="xs" c="dimmed">
            —
          </Text>
        ),
    },
    {
      key: 'assets',
      defaultHidden: true,
      nowrap: true,
      header: 'Assets held',
      align: 'right',
      render: (r) => (
        <Text size="sm" c={r.assets_held ? 'orange' : 'dimmed'} className="num">
          {r.assets_held}
        </Text>
      ),
    },
    ...(showRehire
      ? [
          {
            key: 'rehired',
            header: 'Rehired',
            render: (r) =>
              rehireStatus(r) ? (
                <div>
                  <StatusPill tone={rehireStatus(r).tone}>{rehireStatus(r).label}</StatusPill>
                  {r.rehired_on ? (
                    <Text size="xs" c="dimmed">
                      {fmtAd(r.rehired_on)}
                    </Text>
                  ) : null}
                </div>
              ) : null,
          },
          {
            key: 'actions',
            header: '',
            align: 'right',
            render: (r) =>
              canRehire(r) ? (
                <Menu position="bottom-end" withinPortal>
                  <Menu.Target>
                    <ActionIcon variant="subtle" color="gray" aria-label={`More for ${r.name_en}`}>
                      <IconDots {...ICON} />
                    </ActionIcon>
                  </Menu.Target>
                  <Menu.Dropdown>
                    <Menu.Item onClick={() => setRehire(r)}>Rehire</Menu.Item>
                  </Menu.Dropdown>
                </Menu>
              ) : null,
          },
        ]
      : []),
  ];
  return (
    <Stack gap="md">
      {tab === 'open' && q.data ? (
        <StatStrip
          label="Exits in progress"
          stats={[
            {
              key: 'p',
              label: 'Waiting for approval',
              value: count('pending'),
              help: 'Resignations and recorded exits that nobody has approved yet.',
              ...(count('pending') || stage === 'pending' ? { onClick: () => toggle('pending'), active: stage === 'pending' } : {}),
            },
            {
              key: 'n',
              label: 'Serving notice',
              value: count('accepted'),
              help: 'Approved exits not completed yet, including those past their last working day.',
              ...(count('accepted') || stage === 'accepted' ? { onClick: () => toggle('accepted'), active: stage === 'accepted' } : {}),
            },
            {
              key: 'c',
              label: 'Clearance overdue',
              value: count('overdue'),
              tone: count('overdue') ? 'warn' : 'ok',
              help: 'Approved exits whose last working day has passed but which are not completed yet.',
              ...(count('overdue') || stage === 'overdue' ? { onClick: () => toggle('overdue'), active: stage === 'overdue' } : {}),
            },
          ]}
        />
      ) : null}
      <Group justify="space-between" wrap="wrap" align="flex-start">
        <SegmentedControl
          value={tab}
          onChange={(v) => setF({ status: v, filter: '' })}
          orientation={tabsOrientation}
          fullWidth={tabsOrientation === 'vertical'}
          w={tabsOrientation === 'vertical' ? '100%' : undefined}
          aria-label="Which exits"
          data={EXIT_TABS.map((t) => ({ value: t.value, label: tabLabel(t.value, q.data?.counts) }))}
        />
        <Button leftSection={<IconPlus {...ICON} />} onClick={() => setRec({ ...NEW_EXIT })}>
          Record an exit
        </Button>
      </Group>
      {/* RigoHR's filters: a name, the separation dates, the pay period, and the place (branch, department, level). */}
      <Group gap="sm" wrap="wrap" align="flex-end">
        <TextInput
          label="Search"
          placeholder="Name or code"
          leftSection={<IconSearch {...ICON} />}
          value={f.search}
          onChange={(e) => setF({ search: e.currentTarget.value })}
          w={{ base: '100%', sm: 220 }}
          data-list-search
        />
        <DateField
          label="Last working day from"
          value={f.lwdFrom || null}
          onChange={(v) => setF({ lwdFrom: v ?? '' })}
          w={{ base: 'calc(50% - 6px)', xs: 180 }}
        />
        <DateField label="To" value={f.lwdTo || null} onChange={(v) => setF({ lwdTo: v ?? '' })} w={{ base: 'calc(50% - 6px)', xs: 180 }} />
        <Select
          label="Pay period"
          placeholder="Any"
          clearable
          value={f.when || null}
          onChange={(v) => setF({ when: v ?? '' })}
          w={{ base: 'calc(50% - 6px)', xs: 150 }}
          data={PAY_PERIODS.map((p) => ({ value: p.value, label: p.label }))}
        />
        <Select
          label="Branch"
          placeholder="All branches"
          clearable
          searchable
          value={f.branchId || null}
          onChange={(v) => setF({ branchId: v ?? '' })}
          w={{ base: 'calc(50% - 6px)', xs: 180 }}
          data={branches.map((b) => ({ value: b.id, label: b.name_en }))}
        />
        <Select
          label="Department"
          placeholder="All departments"
          clearable
          searchable
          value={f.orgUnitId || null}
          onChange={(v) => setF({ orgUnitId: v ?? '' })}
          w={{ base: 'calc(50% - 6px)', xs: 200 }}
          data={units.map((u) => ({ value: u.id, label: u.name_en }))}
        />
        <Select
          label="Level"
          placeholder="All levels"
          clearable
          searchable
          value={f.level || null}
          onChange={(v) => setF({ level: v ?? '' })}
          w={{ base: 'calc(50% - 6px)', xs: 160 }}
          data={q.data?.levels ?? (f.level ? [f.level] : [])}
        />
        {filtered ? (
          <Button
            variant="subtle"
            size="compact-sm"
            mb={6}
            leftSection={<IconFilterOff size={14} stroke={1.6} />}
            onClick={() => setF(NO_FILTERS)}
          >
            Clear filters
          </Button>
        ) : null}
        {q.data ? (
          <Text size="sm" c="dimmed" ml="auto" className="num" aria-live="polite">
            {plural(total, 'exit', 'exits')}
            {tab === 'open' && q.data.payPeriod ? `. This pay period: ${q.data.payPeriod}` : ''}
          </Text>
        ) : null}
      </Group>
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        caption="Exits"
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        onRowClick={(r) => setOpenId(r.id)}
        rowLabel={(r) => `Open the exit of ${r.name_en}`}
        pagination={{
          page: q.data?.page ?? params.page,
          pageSize: size,
          total,
          onChange: ({ page, pageSize: n }) => {
            if (n !== size) {
              setPageSize(n);
              setUrl({ page: 1 });
            } else setUrl({ page });
          },
        }}
        pageSizes={PAGE_SIZES}
        columnsId="exits"
        exportCsv={{ filename: exitCsvName(tab).replace(/\.csv$/, ''), onExport: () => lifecycle.exitsCsv(params, exitCsvName(tab)) }}
        emptyTitle={
          stage
            ? 'No exits at this stage'
            : filtered
              ? 'No exits match these filters'
              : tab === 'open'
                ? 'Nobody is leaving right now'
                : tab === 'rehired'
                  ? 'Nobody has been rehired'
                  : tab === 'declined'
                    ? 'No declined or cancelled exits'
                    : 'No exits recorded'
        }
        emptyHint={
          stage
            ? 'Every exit in progress is at another stage.'
            : filtered
              ? 'Try another name or date, or clear the filters.'
              : 'Resignations submitted by employees appear here, or record a termination, retirement or contract end.'
        }
        {...(stage
          ? { emptyAction: { label: 'Show all in progress', onClick: () => setF({ filter: '' }) } }
          : filtered
            ? { emptyAction: { label: 'Clear filters', onClick: () => setF(NO_FILTERS) } }
            : {})}
        columns={columns}
      />
      <ExitDrawer
        exitId={openId}
        onClose={() => setOpenId(null)}
        onRehire={(x) => setRehire(x)}
        onChanged={() => {
          void q.reload();
        }}
      />
      <RehireDrawer
        exit={rehire}
        onClose={() => setRehire(null)}
        onDone={() => {
          setRehire(null);
          setOpenId(null);
          void q.reload();
        }}
      />
      <Modal opened={!!rec} onClose={() => setRec(null)} title="Record an exit" centered size="lg">
        {rec ? (
          <Stack>
            <EmployeePicker value={rec.employeeId} onChange={(id) => setRec({ ...rec, employeeId: id })} required />
            <ExitFacts employeeId={rec.employeeId} lwd={rec.lwd} />
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <Select
                label="Type"
                value={rec.kind}
                allowDeselect={false}
                onChange={(v) => v && setRec({ ...rec, kind: v, voluntary: v === 'resignation' || v === 'retirement' })}
                data={Object.keys(EXIT_KIND_LABEL).map((k) => ({ value: k, label: EXIT_KIND_LABEL[k] }))}
              />
              <DateField label="Last working day" value={rec.lwd} onChange={(v) => setRec({ ...rec, lwd: v })} required />
              {reasonChoices.length ? (
                <Select
                  label="Reason"
                  required
                  searchable
                  value={rec.reasonCategory}
                  onChange={(v) => setRec({ ...rec, reasonCategory: v })}
                  data={reasonChoices}
                />
              ) : (
                <TextInput
                  label="Reason"
                  maxLength={200}
                  value={rec.reasonCategory ?? ''}
                  onChange={(e) => setRec({ ...rec, reasonCategory: e.currentTarget.value || null })}
                />
              )}
              <Switch
                label="Voluntary (the employee chose to leave)"
                mt={{ sm: 30 }}
                checked={rec.voluntary}
                onChange={(e) => setRec({ ...rec, voluntary: e.currentTarget.checked })}
              />
            </SimpleGrid>
            <Textarea
              label="Notes"
              value={rec.reason}
              onChange={(e) => setRec({ ...rec, reason: e.currentTarget.value })}
              autosize
              minRows={2}
            />
            {SEPARATION_FLAGS.map((fl) => (
              <Switch
                key={fl.key}
                label={fl.label}
                description={fl.help}
                checked={rec[fl.key]}
                onChange={(e) => setRec({ ...rec, [fl.key]: e.currentTarget.checked })}
              />
            ))}
            {rec.doNotProcessPay || rec.withoutSettlement ? (
              <TextInput
                label="Why"
                value={rec.flagsNote}
                onChange={(e) => setRec({ ...rec, flagsNote: e.currentTarget.value })}
                maxLength={500}
              />
            ) : null}
            {rec.employeeId ? (
              <ApprovalChainPreview objectType={rec.kind === 'termination' ? 'termination' : 'separation'} employeeId={rec.employeeId} />
            ) : null}
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setRec(null)}>
                Cancel
              </Button>
              <Button
                disabled={!rec.employeeId || !rec.lwd || (reasonChoices.length > 0 && !rec.reasonCategory)}
                onClick={() => setConfirmRec(true)}
              >
                Record exit
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>
      <ConfirmDialog
        opened={confirmRec}
        onClose={() => setConfirmRec(false)}
        title="Record this exit?"
        confirmLabel="Record exit"
        message={`The employee's exit date becomes ${rec?.lwd ? fmtAd(rec.lwd) : 'the last working day'}. They can sign in until then, and the exit clearance checklist starts now.`}
        onConfirm={save}
      />
    </Stack>
  );
}

export default function ExitsPage() {
  const [{ tab }, setFilters] = useUrlFilters(EXIT_FILTERS);
  return (
    <Stack gap="md">
      <PageHeader
        title="Exits"
        subtitle="Resignations and other exits: approval, notice, clearance by each department, the exit interview and the final settlement."
      />
      <SegmentedControl
        value={tab}
        onChange={(v) => setFilters({ tab: v })}
        style={{ alignSelf: 'flex-start' }}
        data={[
          { value: 'exits', label: 'Exits' },
          { value: 'templates', label: 'Clearance checklists' },
          { value: 'questions', label: 'Interview questions' },
        ]}
      />
      {tab !== 'templates' && tab !== 'questions' ? <ExitsList /> : null}
      {tab === 'templates' ? <TemplatesPanel kind="offboarding" /> : null}
      {tab === 'questions' ? <QuestionsEditor /> : null}
    </Stack>
  );
}
