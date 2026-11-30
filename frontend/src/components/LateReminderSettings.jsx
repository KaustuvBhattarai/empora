import { Anchor, Button, Group, Paper, Stack, Switch, Text, TextInput, Textarea, UnstyledButton } from '@mantine/core';
import { useEffect, useRef, useState } from 'react';
import { notifications as notificationsApi, settings as settingsApi } from '../api';
import { batchText, insertPlaceholder, reminderRule, unknownPlaceholders } from '../lib/lateReminder';
import { toast } from '../lib/toast';
import { Drawer } from './Panel';

/** A placeholder chip: a quiet pill that inserts its token at the cursor. */
function PlaceholderChip({ name, onPick }) {
  return (
    <UnstyledButton
      onClick={() => onPick(name)}
      px={10}
      py={2}
      style={{ border: '1px solid var(--hj-line-soft)', borderRadius: 999, fontSize: 13 }}
      aria-label={`Insert {${name}}`}
    >
      {`{${name}}`}
    </UnstyledButton>
  );
}

/** Edit template: the subject and the message used for the in-app notification and the email. */
function TemplateDrawer({ opened, onClose }) {
  const [t, setT] = useState(null);
  const [subject, setSubject] = useState('');
  const [body, setBody] = useState('');
  const [busy, setBusy] = useState(false);
  const area = useRef(null);
  useEffect(() => {
    if (!opened) return;
    let live = true;
    notificationsApi
      .template('late_check_in')
      .then((r) => {
        if (!live) return;
        setT(r);
        setSubject(r.subject);
        setBody(r.body);
      })
      .catch((e) => toast.err(e, 'Could not load the template'));
    return () => {
      live = false;
    };
  }, [opened]);
  const pick = (name) => {
    const el = area.current;
    const r = insertPlaceholder(body, name, el?.selectionStart ?? body.length, el?.selectionEnd ?? body.length);
    setBody(r.text);
    requestAnimationFrame(() => {
      if (!el) return;
      el.focus();
      el.setSelectionRange(r.cursor, r.cursor);
    });
  };
  const unknown = t ? unknownPlaceholders(`${subject} ${body}`, t.placeholders) : [];
  const save = async () => {
    setBusy(true);
    try {
      await notificationsApi.saveTemplate('late_check_in', { subject, body });
      toast.ok('Template saved.');
      onClose();
    } catch (e) {
      toast.err(e, 'Not saved');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened={opened} onClose={onClose} size="lg" title="Edit template">
      {t ? (
        <Stack gap="md">
          <Text size="sm" c="dimmed">
            {t.usedFor}
          </Text>
          <TextInput label="Subject" value={subject} onChange={(e) => setSubject(e.currentTarget.value)} required />
          <div>
            <Text size="sm" fw={500}>
              Placeholders
            </Text>
            <Text size="xs" c="dimmed" mb={6}>
              Pick one to insert it at the cursor.
            </Text>
            <Group gap={6}>
              {t.placeholders.map((p) => (
                <PlaceholderChip key={p} name={p} onPick={pick} />
              ))}
            </Group>
          </div>
          <Textarea
            ref={area}
            label="Message"
            description="Used for both the in-app notification and the email."
            value={body}
            onChange={(e) => setBody(e.currentTarget.value)}
            autosize
            minRows={8}
            required
            error={unknown.length ? `Not a placeholder: ${unknown.map((u) => `{${u}}`).join(', ')}` : null}
          />
          <Group justify="space-between">
            <Button
              variant="subtle"
              onClick={() => {
                setSubject(t.default.subject);
                setBody(t.default.body);
              }}
            >
              Reset to default
            </Button>
            <Group gap="sm">
              <Button variant="default" onClick={onClose}>
                Cancel
              </Button>
              <Button loading={busy} disabled={!subject.trim() || !body.trim() || unknown.length > 0} onClick={() => void save()}>
                Save template
              </Button>
            </Group>
          </Group>
        </Stack>
      ) : (
        <Text size="sm" c="dimmed">
          Loading…
        </Text>
      )}
    </Drawer>
  );
}

function Row({ label, description, children }) {
  return (
    <Group justify="space-between" wrap="nowrap" gap="xl" py="sm" style={{ borderTop: '1px solid var(--hj-line-soft)' }}>
      <div style={{ minWidth: 0 }}>
        <Text size="sm" fw={500}>
          {label}
        </Text>
        {description ? (
          <Text size="sm" c="dimmed">
            {description}
          </Text>
        ) : null}
      </div>
      {children}
    </Group>
  );
}

/**
 * Settings → Notifications → Late check-ins (Rigo's Reminders › Automation): one batch a day at a set time to the
 * people who checked in late, in-app and optionally by email, with an editable message.
 */
export function LateReminderSettings({ value, onSaved }) {
  const saved = reminderRule(value);
  const [rule, setRule] = useState(saved);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  useEffect(() => setRule(reminderRule(value)), [value]);
  const dirty = JSON.stringify(rule) !== JSON.stringify(saved);
  const set = (k, v) => setRule({ ...rule, [k]: v });
  const save = async () => {
    setBusy(true);
    try {
      await settingsApi.put('notifications.policy', { ...value, lateReminder: rule });
      toast.ok('Late check-in reminder saved.');
      onSaved();
    } catch (e) {
      toast.err(e, 'Not saved');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Paper withBorder px="lg" py="md">
      <Group justify="space-between" wrap="nowrap" mb="sm">
        <div>
          <Text fw={600}>Late check-ins</Text>
          <Text size="sm" c="dimmed">
            Notify employees who checked in past their designated time, in one batch at a fixed time.
          </Text>
        </div>
        <Switch checked={rule.enabled} onChange={(e) => set('enabled', e.currentTarget.checked)} aria-label="Late check-ins" />
      </Group>
      <Row label="Send at" description={batchText(rule)}>
        <TextInput
          type="time"
          w={140}
          value={rule.at}
          onChange={(e) => set('at', e.currentTarget.value)}
          disabled={!rule.enabled}
          aria-label="Send at"
        />
      </Row>
      <Row label="Send on weekly off days">
        <Switch
          checked={rule.onWeeklyOff}
          disabled={!rule.enabled}
          onChange={(e) => set('onWeeklyOff', e.currentTarget.checked)}
          aria-label="Send on weekly off days"
        />
      </Row>
      <Row label="Send on public holidays">
        <Switch
          checked={rule.onHolidays}
          disabled={!rule.enabled}
          onChange={(e) => set('onHolidays', e.currentTarget.checked)}
          aria-label="Send on public holidays"
        />
      </Row>
      <Row label="Also send by email">
        <Switch
          checked={rule.email}
          disabled={!rule.enabled}
          onChange={(e) => set('email', e.currentTarget.checked)}
          aria-label="Also send by email"
        />
      </Row>
      <Stack gap="sm" pt="sm" style={{ borderTop: '1px solid var(--hj-line-soft)' }}>
        <Anchor component="button" type="button" size="sm" onClick={() => setEditing(true)} style={{ alignSelf: 'flex-start' }}>
          Edit template
        </Anchor>
        <Text size="xs" c="dimmed">
          In-app notifications are always sent. Checks run every 5 minutes, so a batch can go out a few minutes after the time you set.
          People with No Late E-Mail in their attendance rules are left out.
        </Text>
        <Group justify="flex-end">
          <Button loading={busy} disabled={!dirty || (rule.enabled && !rule.at)} onClick={() => void save()}>
            Save changes
          </Button>
        </Group>
      </Stack>
      <TemplateDrawer opened={editing} onClose={() => setEditing(false)} />
    </Paper>
  );
}
