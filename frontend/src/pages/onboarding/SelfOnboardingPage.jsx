import { Alert, Anchor, Box, Button, Collapse, Divider, Group, Image, Progress, Stack, Stepper, Text, Title } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { IconArrowLeft, IconArrowRight, IconCheck, IconChevronDown } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { onboarding as api } from '../../api/people';
import { useAuth } from '../../auth/AuthProvider';
import { AuthLayout } from '../../components/AuthLayout';
import { ErrorState, LoadingState } from '../../components/feedback';
import { initialValue, SectionForm, toPayload } from '../../components/people/ProfileSections';
import { StatusBadge } from '../../components/StatusBadge';
import { loadError, sentence } from '../../lib/errors';
import { PHONE } from '../../lib/media';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { DocumentsStep } from './DocumentsStep';
import {
  canSubmit,
  ITEM_STATE,
  itemsOf,
  keepSteps,
  missingMessage,
  neededFields,
  pickNeeded,
  pickOther,
  progress,
  resumeAt,
  STEPS,
  stillMissing,
} from './onboardingSteps';
import { PassportPhotoStep } from './PassportPhotoStep';

const SECRET = new Set(['pan', 'bankAccount', 'citizenshipNo', 'passportNo', 'licenceNo', 'nationalId']);

/**
 * A step's error in words: the form's field messages (a missing value is "Name is required.", named from the end of
 * the field's path, once however many rows lack it), or the server's sentence ("This PAN is already used ...").
 */
const FIELD_WORDS = { name: 'Name', relation: 'Relation', phone: 'Phone', institution: 'Institution', district: 'District' };
function issueText(i) {
  const last = String(i.path ?? '')
    .split('.')
    .pop();
  const field = FIELD_WORDS[last] ?? (last ? last.replace(/([a-z])([A-Z])/g, '$1 $2').replace(/^./, (c) => c.toUpperCase()) : '');
  return /^expected a value/i.test(i.message ?? '') && field ? `${field} is required.` : sentence(i.message);
}
const stepError = (e) => (e?.issues?.length ? [...new Set(e.issues.map(issueText))].join(' ') : loadError(e));

/** What a section's form starts from: the profile, then what this onboarding saved (secret numbers stay blank). */
function startValue(section, s) {
  const draft = s.draft?.[section];
  const base = initialValue(section, s.profile);
  if (!draft) return base;
  return { ...base, ...Object.fromEntries(Object.entries(draft).map(([k, v]) => [k, SECRET.has(k) ? '' : v])) };
}

/** The masked numbers the forms say a blank keeps: the profile's, or this onboarding's when given here. */
function maskedOf(s) {
  const secrets = (o) => Object.fromEntries(Object.entries(o ?? {}).filter(([k, v]) => SECRET.has(k) && v));
  return { bank: { ...s.profile.bank, ...secrets(s.draft?.bank) }, ids: { ...s.profile.ids, ...secrets(s.draft?.ids) } };
}

function ItemState({ state }) {
  const m = ITEM_STATE[state] ?? ITEM_STATE.missing;
  return <StatusBadge label={m.label} tone={m.tone} />;
}

/** The required items of a step, each with where it stands. */
function Needed({ items }) {
  if (!items.length) return null;
  return (
    <Stack gap={6}>
      {items.map((i) => (
        <Group key={i.key} justify="space-between" wrap="nowrap" gap="sm">
          <Text size="sm">{i.label}</Text>
          <ItemState state={i.state} />
        </Group>
      ))}
    </Stack>
  );
}

function StepButtons({ onBack, onNext, busy, nextLabel = 'Save and continue', disabled }) {
  return (
    <Group justify="space-between" mt="md">
      <Button variant="subtle" color="gray" leftSection={<IconArrowLeft size={16} stroke={1.6} />} onClick={onBack} disabled={busy}>
        Back
      </Button>
      <Button rightSection={<IconArrowRight size={16} stroke={1.6} />} loading={busy} disabled={disabled} onClick={onNext}>
        {nextLabel}
      </Button>
    </Group>
  );
}

/** A step of details: the profile form for each of its sections, saved to the onboarding draft. */
function FieldStep({ step, s, kept, onKeep, onSaved, onChanged, onBack }) {
  const waiting = step.sections.filter((sec) => s.pendingSections.includes(sec));
  const sections = step.sections.filter((sec) => !waiting.includes(sec));
  // What was typed and not saved is kept by the page, so going Back and forward again does not lose it.
  const [values, setValues] = useState(() => kept ?? Object.fromEntries(sections.map((sec) => [sec, startValue(sec, s)])));
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [more, setMore] = useState(false);
  const masked = maskedOf(s);
  const need = neededFields(step, s.items);
  const first = sections.filter((sec) => need[sec]);
  const other = sections.filter((sec) => need[sec] !== true);
  const form = (sec, pick) => (
    <SectionForm
      section={sec}
      value={values[sec]}
      masked={masked}
      pick={pick}
      onChange={(v) => {
        const next = { ...values, [sec]: v };
        setValues(next);
        onKeep(next);
        setError(null);
      }}
    />
  );
  const titled = (list, sec) =>
    list.length > 1 ? <Divider my="xs" label={sec === 'emergency' ? 'Emergency contact' : 'Contact'} labelPosition="left" /> : null;
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      let next = s;
      for (const sec of sections) next = await api.saveStep(sec, toPayload(sec, values[sec]));
      // What was typed is kept in the draft either way; the next step opens only when nothing required is missing.
      const left = stillMissing(step.key, next.items);
      if (left.length) {
        onChanged(next);
        setError(missingMessage(left));
      } else onSaved(next);
    } catch (e) {
      setError(stepError(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="md">
      <Needed items={itemsOf(step.key, s.items)} />
      {waiting.length ? (
        <Text size="sm" c="dimmed">
          A change you asked for here is already waiting for HR.
        </Text>
      ) : null}
      {first.length ? (
        first.map((sec) => (
          <Box key={sec}>
            {titled(first, sec)}
            {form(sec, pickNeeded(need[sec]))}
          </Box>
        ))
      ) : (
        <Text size="sm" c="dimmed">
          Nothing more is needed here.
        </Text>
      )}
      {other.length ? (
        <Box>
          <Button
            variant="subtle"
            color="gray"
            px={0}
            onClick={() => setMore((o) => !o)}
            aria-expanded={more}
            rightSection={
              <IconChevronDown
                size={16}
                stroke={1.6}
                style={{ transform: more ? 'rotate(180deg)' : undefined, transition: 'transform 150ms' }}
              />
            }
          >
            Other details (optional)
          </Button>
          <Collapse expanded={more}>
            <Stack gap="md" pt="xs">
              {other.map((sec) => (
                <Box key={sec}>
                  {titled(other, sec)}
                  {form(sec, pickOther(need[sec]))}
                </Box>
              ))}
            </Stack>
          </Collapse>
        </Box>
      ) : null}
      {error ? (
        <Alert color="red" variant="light" role="alert">
          {error}
        </Alert>
      ) : null}
      <StepButtons onBack={onBack} onNext={() => void save()} busy={busy} />
    </Stack>
  );
}

function Welcome({ s, user, onStart }) {
  const p = progress(s.items);
  const steps = keepSteps([], s.items);
  const first = (user?.name ?? s.employee.name ?? '').split(' ')[0];
  return (
    <Stack gap="lg">
      <Stack gap="xs" align="flex-start">
        {s.company.logo ? <Image src={s.company.logo} alt="" h={44} w="auto" fit="contain" /> : null}
        <Text size="sm" c="dimmed">
          {s.company.name}
        </Text>
        <Title order={1} fz={28}>
          Welcome{first ? `, ${first}` : ''}
        </Title>
        <Text c="dimmed">
          Before you start, HR needs a few details from you. It takes about ten minutes, and you can stop and come back.
        </Text>
      </Stack>
      <Stack gap={6}>
        <Group justify="space-between">
          <Text size="sm" fw={500}>
            {p.done} of {p.total} done
          </Text>
          <Text size="sm" c="dimmed">
            {p.percent}%
          </Text>
        </Group>
        <Progress value={p.percent} size="sm" radius="xl" aria-label="Onboarding progress" />
      </Stack>
      <Stack gap={8}>
        <Text size="sm" fw={600}>
          What we need
        </Text>
        {steps.map((st) => (
          <Group key={st.key} justify="space-between" wrap="nowrap">
            <Text size="sm">{st.title}</Text>
            <Text size="sm" c="dimmed">
              {itemsOf(st.key, s.items)
                .filter((i) => i.state === 'missing')
                .map((i) => i.label)
                .join(', ') || 'Filled in'}
            </Text>
          </Group>
        ))}
      </Stack>
      <Button size="md" rightSection={<IconArrowRight size={18} stroke={1.6} />} onClick={onStart}>
        {p.done ? 'Continue' : 'Start'}
      </Button>
    </Stack>
  );
}

function Review({ s, steps, onBack, onSubmit, busy }) {
  const ready = canSubmit(s.items);
  return (
    <Stack gap="md">
      <Text size="sm" c="dimmed">
        Check what you are sending. HR reviews your details; you can use Empora straight away.
      </Text>
      {steps.map((st) => (
        <Stack key={st.key} gap={6}>
          <Text size="sm" fw={600}>
            {st.title}
          </Text>
          <Needed items={itemsOf(st.key, s.items)} />
        </Stack>
      ))}
      {!ready ? (
        <Alert color="orange" variant="light">
          Something required is still missing. Go back to the steps marked Missing.
        </Alert>
      ) : null}
      <StepButtons onBack={onBack} onNext={onSubmit} busy={busy} nextLabel="Submit" disabled={!ready} />
    </Stack>
  );
}

/**
 * Self-onboarding: a new employee's first sign-in fills in what HR has not, uploads the required documents and a
 * passport-size photo, then reaches the app (the tour takes over on Home). Each step saves as it goes; the server keeps
 * every other page closed until this is submitted (core/api.IsSignedIn).
 */
export default function SelfOnboardingPage() {
  const { user, refresh, logout } = useAuth();
  const nav = useNavigate();
  const phone = useMediaQuery(PHONE);
  const q = useQuery(() => api.mine(), []);
  const [shown, setShown] = useState(null);
  const [at, setAt] = useState(-1);
  const [typed, setTyped] = useState({});
  const [busy, setBusy] = useState(false);
  const s = q.data;
  useEffect(() => {
    if (s) setShown((prev) => keepSteps(prev ?? [], s.items).map((x) => x.key));
  }, [s]);
  const steps = STEPS.filter((x) => (shown ?? []).includes(x.key));

  const goHome = async () => {
    await refresh();
    nav('/', { replace: true });
  };
  const saved = (next) => {
    q.setData(next);
    setAt((i) => i + 1);
    window.scrollTo?.({ top: 0 });
  };
  const submit = async () => {
    setBusy(true);
    try {
      await api.submit();
      toast.ok('Thank you. HR will check your details.', 'Onboarding done');
      await goHome();
    } catch (e) {
      toast.err(e);
      await q.reload();
    } finally {
      setBusy(false);
    }
  };

  let body;
  if (q.error) body = <ErrorState title="Your onboarding could not be loaded" error={q.error} onRetry={() => void q.reload()} />;
  else if (!s || !shown) body = <LoadingState label="Loading your onboarding" lines={5} />;
  else if (s.status !== 'pending')
    body = (
      <Stack gap="md" align="flex-start">
        <Title order={1} fz={26}>
          You are all set
        </Title>
        <Text c="dimmed">{s.status === 'submitted' ? 'HR is checking the details you sent.' : 'There is nothing for you to fill in.'}</Text>
        <Button rightSection={<IconArrowRight size={16} stroke={1.6} />} onClick={() => void goHome()}>
          Go to Home
        </Button>
      </Stack>
    );
  else if (at < 0) body = <Welcome s={s} user={user} onStart={() => setAt(resumeAt(steps, s.items))} />;
  else {
    const step = steps[at];
    const back = () => setAt((i) => i - 1);
    body = (
      <Stack gap="lg">
        {/* Numbered dots only: the step's name is the heading below, so the bar fits the card at any width and with
            any number of steps. Each dot keeps its name for screen readers and as a hover hint. */}
        <Stepper
          active={at}
          onStepClick={(i) => i < at && setAt(i)}
          size="xs"
          iconSize={phone ? 22 : 26}
          allowNextStepsSelect={false}
          wrap={false}
          styles={{ separator: { marginInline: phone ? 2 : 8, minWidth: phone ? 2 : 8 } }}
        >
          {steps.map((st) => (
            <Stepper.Step key={st.key} aria-label={st.title} title={st.title} />
          ))}
          <Stepper.Step aria-label="Review" title="Review and submit" icon={<IconCheck size={14} />} />
        </Stepper>
        <Stack gap={2}>
          <Text size="xs" c="dimmed">
            Step {at + 1} of {steps.length + 1}
          </Text>
          <Title order={2} fz={22}>
            {step ? step.title : 'Review and submit'}
          </Title>
        </Stack>
        {!step ? (
          <Review
            s={s}
            steps={STEPS.filter((x) => itemsOf(x.key, s.items).length)}
            onBack={back}
            onSubmit={() => void submit()}
            busy={busy}
          />
        ) : step.key === 'documents' ? (
          <DocumentsStep s={s} onChanged={(next) => q.setData(next)} onBack={back} onNext={() => setAt((i) => i + 1)} />
        ) : step.key === 'photo' ? (
          <PassportPhotoStep s={s} onChanged={(next) => q.setData(next)} onBack={back} onNext={() => setAt((i) => i + 1)} />
        ) : (
          <FieldStep
            key={step.key}
            step={step}
            s={s}
            kept={typed[step.key]}
            onKeep={(v) => setTyped((t) => ({ ...t, [step.key]: v }))}
            onSaved={saved}
            onChanged={(next) => q.setData(next)}
            onBack={back}
          />
        )}
      </Stack>
    );
  }

  return (
    <AuthLayout
      title="Welcome"
      width={640}
      below={
        <Anchor
          component="button"
          type="button"
          size="sm"
          onClick={async () => {
            await logout();
            nav('/login');
          }}
        >
          Sign out
        </Anchor>
      }
    >
      {body}
    </AuthLayout>
  );
}
