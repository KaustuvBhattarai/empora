import { Alert, Box, Button, Group, Modal, SimpleGrid, Stack, Text, Title } from '@mantine/core';
import { IconAlertTriangle } from '@tabler/icons-react';
import { useCallback, useEffect, useId, useRef, useState, useSyncExternalStore } from 'react';
import { useBlocker } from 'react-router-dom';
import { errorMessage } from '../api/client';
import { plainLabel, problemsOf, serverProblems, summaryText } from '../lib/formFeedback';
import { anyDirty, FRONT_DIALOG_Z, leaving, markClean, markDirty, snapshot, subscribe, unsavedMessage } from '../lib/unsaved';

/**
 * Form building blocks (audit 03 FRM-1 to FRM-3): sections that say what a group of fields is for, a responsive grid
 * instead of fixed pixel widths, and an action row that can stay in view at the bottom of a long form. Fields
 * themselves stay Mantine inputs with a visible `label`, a `description` for help and an `error` for validation
 * (lib/errors fieldErrors turns a server response into those).
 */

/** A titled group of fields with an optional one-line purpose. Renders a heading (`order`, default 3). */
export function FormSection({ title, description, order = 3, children, actions }) {
  return (
    <Box component="section" mb="lg">
      {title ? (
        <Group justify="space-between" align="flex-end" mb={description ? 4 : 'sm'} wrap="wrap" gap="xs">
          <Title order={order} fz={order <= 2 ? 'lg' : 'md'} fw={600}>
            {title}
          </Title>
          {actions}
        </Group>
      ) : null}
      {description ? (
        <Text size="sm" c="dimmed" mb="sm" maw={680}>
          {description}
        </Text>
      ) : null}
      <Stack gap="sm">{children}</Stack>
    </Box>
  );
}

/** Fields side by side on wide screens, one per row on phones. `cols`: columns from the small breakpoint up. */
export function FormGrid({ cols = 2, children, spacing = 'md' }) {
  return (
    <SimpleGrid cols={{ base: 1, sm: Math.min(cols, 2), md: cols }} spacing={spacing} verticalSpacing="sm">
      {children}
    </SimpleGrid>
  );
}

/**
 * The form's buttons, primary last (on the right). `sticky` keeps them in view at the bottom of a long form or
 * drawer; `note` says what happens after submitting or why the button is disabled.
 */
export function FormActions({ children, sticky, note }) {
  return (
    <Group
      justify={note ? 'space-between' : 'flex-end'}
      gap="sm"
      wrap="wrap"
      py="sm"
      mt="md"
      style={
        sticky
          ? {
              position: 'sticky',
              bottom: 0,
              zIndex: 2,
              background: 'var(--hj-surface)',
              borderTop: '1px solid var(--hj-line)',
            }
          : undefined
      }
    >
      {note ? (
        <Text size="sm" c="dimmed" style={{ flex: '1 1 240px' }}>
          {note}
        </Text>
      ) : null}
      <Group gap="sm" wrap="wrap" justify="flex-end">
        {children}
      </Group>
    </Group>
  );
}

/** The accessible name of a field, for the summary: its label, aria-label, or the label it points at. */
function nameOf(el) {
  const by = el.getAttribute('aria-labelledby');
  const labelled = by ? document.getElementById(by.split(' ')[0])?.textContent : null;
  const own = el.getAttribute('aria-label');
  // A DateField's name is "From date, 2083-08-12": the part before the value.
  return plainLabel(el.labels?.[0]?.textContent ?? labelled ?? (own ? own.split(',')[0] : ''));
}

/**
 * Feedback for a form (UX-005): errors shown at each field, the first problem focused, a summary read out to screen
 * readers, and a server rejection that names no field shown in the form instead of in a passing toast.
 *
 *   const fb = useFormFeedback();
 *   <FormShell feedback={fb} validate={() => ({ reason: reason.trim() ? null : 'Say why' })} onSubmit={save}>
 *     <Textarea label="Reason" required error={fb.errors.reason} onChange={(e) => { setReason(...); fb.clear('reason'); }} />
 *     <FormError feedback={fb} />
 *     <Button type="submit" loading={fb.submitting}>Send request</Button>
 *   </FormShell>
 *
 * Error keys are the server's field names (its `issues[].path`), so a rejection lands at the same fields.
 */
export function useFormFeedback() {
  const formRef = useRef(null);
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState(null);
  const [summary, setSummary] = useState('');
  const [submitting, setSubmitting] = useState(false);

  /** After the errors render: focus the first marked field and say what needs attention. */
  const point = useCallback((found, fallback) => {
    window.requestAnimationFrame(() => {
      const marked = Array.from(formRef.current?.querySelectorAll('[aria-invalid="true"]') ?? []);
      if (!marked.length) {
        // The server named a field this form does not show: its message belongs to the form.
        const text = Object.values(found).join(' ') || fallback;
        setFormError(text);
        setSummary(text);
        return;
      }
      setSummary(summaryText(marked.map(nameOf)));
      marked[0].focus();
    });
  }, []);

  const fail = useCallback(
    (found, fallback = '') => {
      setErrors(found);
      setFormError(null);
      setSummary('');
      point(found, fallback);
    },
    [point],
  );

  const clear = useCallback((name) => {
    setErrors((prev) => {
      if (!prev[name]) return prev;
      const next = { ...prev };
      delete next[name];
      return next;
    });
  }, []);

  /** Run the form's own checks, then its action; a thrown server error goes to the fields it names, or to the form. */
  const run = useCallback(
    async (validate, action) => {
      const found = problemsOf(validate?.());
      if (Object.keys(found).length) {
        fail(found);
        return false;
      }
      setErrors({});
      setFormError(null);
      setSummary('');
      setSubmitting(true);
      try {
        await action?.();
        return true;
      } catch (e) {
        const named = serverProblems(e);
        if (named) fail(named, errorMessage(e));
        else {
          const text = errorMessage(e);
          setFormError(text);
          setSummary(text);
        }
        return false;
      } finally {
        setSubmitting(false);
      }
    },
    [fail],
  );

  /** Back to a clean form (a dialog opened again for another request). */
  const reset = useCallback(() => {
    setErrors({});
    setFormError(null);
    setSummary('');
  }, []);

  return { formRef, errors, formError, summary, submitting, clear, fail, run, reset, setFormError };
}

/**
 * A real `<form>` around a form's fields (UX-005): Enter in a field submits, the submit button stays enabled, and
 * useFormFeedback's summary is announced. `onSubmit` may be async; `validate` returns `{ field: message | null }`.
 */
export function FormShell({ feedback, onSubmit, validate, children, gap = 'md', ...rest }) {
  const submit = (e) => {
    e.preventDefault();
    e.stopPropagation(); // a form inside a dialog opened from another form submits only itself
    if (feedback.submitting) return;
    void feedback.run(validate, onSubmit);
  };
  return (
    <form ref={feedback.formRef} noValidate onSubmit={submit} {...rest}>
      <div role="alert" className="hj-visually-hidden">
        {feedback.summary}
      </div>
      <Stack gap={gap}>{children}</Stack>
    </form>
  );
}

/** Where a rejection that names no field is shown: put it just above the form's buttons. */
export function FormError({ feedback, title = 'Not saved' }) {
  if (!feedback.formError) return null;
  return (
    <Alert variant="light" color="orange" title={title} icon={<IconAlertTriangle size={18} stroke={1.7} />}>
      {feedback.formError}
    </Alert>
  );
}

/**
 * Marks the form it sits in as holding unsaved changes while `when` is true (UX-014). The frame's
 * UnsavedChangesPrompt then asks before a link, the Back button or closing the tab loses them. Changing only the
 * address's filters is not leaving, and neither is being signed out (the sign-in page brings the person back).
 * Turn `when` off while saving, so the save's own navigation goes through.
 */
export function UnsavedChangesGuard({ when, message = 'The changes you made on this page have not been saved.' }) {
  const id = useId();
  useEffect(() => {
    if (when) markDirty(id, message);
    else markClean(id);
  }, [id, when, message]);
  useEffect(() => () => markClean(id), [id]);
  return null;
}

/** The one "Leave without saving?" question of the app, mounted in the frame (Layout). */
export function UnsavedChangesPrompt() {
  useSyncExternalStore(subscribe, snapshot);
  const blocker = useBlocker(useCallback(({ currentLocation, nextLocation }) => leaving(currentLocation, nextLocation), []));
  const isDirty = anyDirty();

  useEffect(() => {
    if (!isDirty) return undefined;
    const warn = (e) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [isDirty]);

  // The form was saved or closed while the question was open: nothing is lost any more, so go on.
  useEffect(() => {
    if (blocker.state === 'blocked' && !isDirty) blocker.proceed();
  }, [blocker, isDirty]);

  return (
    <Modal
      opened={blocker.state === 'blocked'}
      onClose={() => blocker.reset?.()}
      title="Leave without saving?"
      size="sm"
      zIndex={FRONT_DIALOG_Z}
    >
      <Stack gap="md">
        <Text size="sm">{unsavedMessage() || 'The changes you made on this page have not been saved.'} If you leave now, they will be lost.</Text>
        <Group justify="flex-end" gap="sm">
          <Button variant="default" onClick={() => blocker.proceed?.()}>
            Leave without saving
          </Button>
          <Button onClick={() => blocker.reset?.()} data-autofocus>
            Stay on this page
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
