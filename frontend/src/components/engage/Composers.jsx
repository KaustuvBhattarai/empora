import {
  ActionIcon,
  Button,
  Checkbox,
  Chip,
  Group,
  Modal,
  MultiSelect,
  NumberInput,
  Select,
  Stack,
  Switch,
  Text,
  TextInput,
  Textarea,
} from '@mantine/core';
import { IconEye, IconEyeOff } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { engage } from '../../api/engage';
import { flows } from '../../api/flows';
import { employees as employeesApi } from '../../api';
import { insights } from '../../api/insights';
import { people } from '../../api/people';
import { useAuth } from '../../auth/AuthProvider';
import { todayNpt, addDays, plural } from '../../lib/format';
import { AUDIENCES, MEDIUMS, noticeMissing, noticeRequest } from '../../lib/notices';
import { FileUpload } from '../FileUpload';
import { toast } from '../../lib/toast';
import { DateField } from '../BsDatePicker';

/** Give kudos to one or more colleagues, optionally tagged with a company value. */
export function KudosComposer({ opened, onClose, onDone, preset }) {
  const { user } = useAuth();
  const [people, setPeople] = useState([]);
  const [values, setValues] = useState([]);
  const [to, setTo] = useState(preset ?? []);
  const [valueId, setValueId] = useState(null);
  const [message, setMessage] = useState('');
  const [presets, setPresets] = useState([]);
  const [review, setReview] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!opened) return;
    setTo(preset ?? []);
    setValueId(null);
    setMessage('');
    engage
      .colleagues()
      .then((r) => setPeople(r.colleagues))
      .catch(() => setPeople([]));
    engage
      .values()
      .then((r) => {
        setValues(r.values.filter((v) => v.active));
        setPresets(r.kudosPresets ?? []);
        setReview(!!r.reviewCustomKudos);
      })
      .catch(() => setValues([]));
  }, [opened]); // eslint-disable-line react-hooks/exhaustive-deps
  const custom = review && !presets.some((p) => p.trim().toLowerCase() === message.trim().toLowerCase());
  return (
    <Modal opened={opened} onClose={onClose} title="Give kudos" centered size="lg">
      <Stack>
        <MultiSelect
          label="Who are you thanking?"
          placeholder="Search colleagues"
          searchable
          maxValues={10}
          required
          value={to}
          onChange={setTo}
          data={people
            .filter((p) => p.id !== user?.employeeId)
            .map((p) => ({ value: p.id, label: `${p.name}${p.designation ? ` · ${p.designation}` : ''}` }))}
          nothingFoundMessage="Nobody matches that name"
        />
        {values.length ? (
          <div>
            <Text size="sm" fw={500} mb={6}>
              Which value did they show?{' '}
              <Text span c="dimmed" size="sm">
                (optional)
              </Text>
            </Text>
            <Group gap={6}>
              {values.map((v) => (
                <Chip
                  key={v.id}
                  variant="outline"
                  size="sm"
                  checked={valueId === v.id}
                  onChange={() => setValueId(valueId === v.id ? null : v.id)}
                >
                  {v.emoji} {v.name}
                </Chip>
              ))}
            </Group>
          </div>
        ) : null}
        {presets.length ? (
          <Select
            label="Pick a message"
            placeholder="Or write your own below"
            clearable
            data={presets}
            value={presets.includes(message) ? message : null}
            onChange={(v) => setMessage(v ?? '')}
          />
        ) : null}
        <Textarea
          label="Message"
          placeholder="Say what they did and why it mattered"
          description={custom && message.trim() ? 'A message of your own shows once HR has checked it.' : undefined}
          autosize
          minRows={3}
          maxLength={1000}
          required
          value={message}
          onChange={(e) => setMessage(e.currentTarget.value)}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button
            loading={busy}
            disabled={!to.length || message.trim().length < 3}
            onClick={async () => {
              setBusy(true);
              try {
                const r = await engage.giveKudos({ recipientIds: to, valueId, message: message.trim() });
                toast.ok(r.pending ? 'Kudos sent to HR to check. It shows once they publish it.' : 'Kudos sent. They have been notified.');
                onDone();
                onClose();
              } catch (e) {
                toast.err(e, 'Kudos not sent');
              } finally {
                setBusy(false);
              }
            }}
          >
            Send kudos
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** Post an announcement. HR picks any audience; managers post to their own team. */
const EMPTY_NOTICE = {
  title: '',
  body: '',
  audienceKind: 'all',
  audienceIds: [],
  channels: [],
  file: null,
  pinned: false,
  requiresAck: false,
  expiresOn: null,
  popup: false,
  popupUntil: null,
  popupImageWeb: null,
  popupImageMobile: null,
};

/** A saved notice in the composer's form (editing a draft from the Notices page). */
function formOf(n) {
  if (!n) return EMPTY_NOTICE;
  return {
    ...EMPTY_NOTICE,
    title: n.title,
    body: n.body,
    audienceKind: n.audienceKind === 'reports' ? 'all' : n.audienceKind,
    audienceIds: n.audienceIds ?? [],
    channels: n.channels ?? [],
    file: n.fileId ? { id: n.fileId, filename: 'Attached file' } : null,
    pinned: n.pinned,
    requiresAck: n.requiresAck,
    expiresOn: n.expiresOn,
    popup: n.popup,
    popupUntil: n.popupUntil,
    popupImageWeb: n.popupImageWebId ? { id: n.popupImageWebId, filename: 'Saved image' } : null,
    popupImageMobile: n.popupImageMobileId ? { id: n.popupImageMobileId, filename: 'Saved image' } : null,
  };
}

/** The choices for each kind of audience (HR): branches, departments, user groups, levels and employees. */
function useAudienceOptions(opened, isHr) {
  const [opts, setOpts] = useState({ branch: [], department: [], user_group: [], level: [], employees: [] });
  useEffect(() => {
    if (!opened || !isHr) return;
    const named = (rows, label = (r) => r.name) => rows.map((r) => ({ value: r.id, label: label(r) }));
    insights
      .filters()
      .then((f) => setOpts((o) => ({ ...o, branch: named(f.branches), department: named(f.orgUnits) })))
      .catch(() => undefined);
    flows
      .config()
      .then((c) => setOpts((o) => ({ ...o, user_group: named(c.groups ?? []) })))
      .catch(() => undefined);
    people
      .listItems('levels')
      .then((l) => setOpts((o) => ({ ...o, level: named(l.items ?? [], (r) => r.name_en) })))
      .catch(() => undefined);
    employeesApi
      .list({ status: 'active' })
      .then((rows) => setOpts((o) => ({ ...o, employees: named(rows.employees ?? rows ?? [], (r) => `${r.name_en} (${r.emp_code})`) })))
      .catch(() => undefined);
  }, [opened, isHr]);
  return opts;
}

/**
 * Write a notice. HR picks who it is for (everyone, or several branches, departments, user groups, levels or named
 * employees), the mediums besides in-app, an attachment, and saves it as a draft or publishes it (docs/rigo-parity
 * EV-12): only publishing tells anyone. A manager's notice goes to their team at once. With `notice` (a draft), the
 * composer edits it.
 */
export function AnnouncementComposer({ opened, onClose, onDone, notice = null }) {
  const { hasRole } = useAuth();
  const isHr = hasRole('hr');
  const [f, setF] = useState(EMPTY_NOTICE);
  const [busy, setBusy] = useState(null);
  const opts = useAudienceOptions(opened, isHr);
  const set = (patch) => setF((x) => ({ ...x, ...patch }));
  useEffect(() => {
    if (opened) setF(formOf(notice));
  }, [opened, notice]);
  const missing = noticeMissing(f, isHr);
  const kindLabel = AUDIENCES.find((a) => a.value === f.audienceKind)?.label ?? '';

  const save = async (status) => {
    setBusy(status);
    try {
      const body = noticeRequest(f, { isHr, status });
      if (notice) {
        // The same fields as a new notice, less the state: publishing is its own step.
        const { status: _s, ...patch } = body;
        await engage.editAnnouncement(notice.id, patch);
        if (status === 'published') {
          const r = await engage.publishAnnouncement(notice.id);
          toast.ok(`Published. ${plural(r.notified, 'person was', 'people were')} told.`);
        } else toast.ok('Draft saved.');
      } else {
        const r = await engage.postAnnouncement(body);
        toast.ok(
          status === 'draft'
            ? 'Draft saved. Nobody has been told yet.'
            : `Published. ${plural(r.notified, 'person was', 'people were')} told.`,
        );
      }
      onDone();
      onClose();
    } catch (e) {
      toast.err(e, status === 'draft' ? 'Not saved' : 'Not published');
    } finally {
      setBusy(null);
    }
  };

  return (
    <Modal opened={opened} onClose={onClose} title={notice ? 'Edit notice' : 'New notice'} centered size="lg">
      <Stack>
        <TextInput label="Subject" required maxLength={160} value={f.title} onChange={(e) => set({ title: e.currentTarget.value })} />
        <Textarea
          label="Notice"
          description="**bold**, *italic*, lines starting with - for a list, and [text](https://…) for a link."
          required
          autosize
          minRows={4}
          maxLength={8000}
          value={f.body}
          onChange={(e) => set({ body: e.currentTarget.value })}
        />
        {isHr ? (
          <>
            <Select
              label="Send to"
              value={f.audienceKind}
              onChange={(v) => set({ audienceKind: v ?? 'all', audienceIds: [] })}
              data={AUDIENCES}
              allowDeselect={false}
            />
            {f.audienceKind !== 'all' ? (
              <MultiSelect
                label={kindLabel}
                placeholder={`Choose ${kindLabel.toLowerCase()}`}
                required
                searchable
                clearable
                value={f.audienceIds}
                onChange={(v) => set({ audienceIds: v })}
                data={opts[f.audienceKind] ?? []}
                maxDropdownHeight={260}
              />
            ) : null}
            <Checkbox.Group
              label="Medium"
              description="Everyone it reaches sees it in Empora. E-mail and SMS are sent when it is published."
              value={f.channels}
              onChange={(v) => set({ channels: v })}
            >
              <Group gap="md" mt={6}>
                {MEDIUMS.map((m) => (
                  <Checkbox key={m.value} value={m.value} label={m.label} />
                ))}
              </Group>
            </Checkbox.Group>
            <FileUpload purpose="notice_attachment" value={f.file} onChange={(file) => set({ file })} label="Attach a file" />
            <Switch
              label="Pin to the top of the feed and Home"
              checked={f.pinned}
              onChange={(e) => set({ pinned: e.currentTarget.checked })}
            />
            <Switch
              label="Show as a pop-up after sign-in"
              description="Once per person, or until they confirm if you ask for confirmation."
              checked={f.popup}
              onChange={(e) => set({ popup: e.currentTarget.checked })}
            />
            {f.popup ? (
              <DateField
                label="Stop the pop-up after (optional)"
                description="After this day it stays in the feed but no longer pops up."
                value={f.popupUntil}
                onChange={(v) => set({ popupUntil: v })}
                minDate={todayNpt()}
                maxDate={addDays(todayNpt(), 365)}
              />
            ) : null}
            {f.popup ? (
              <Stack gap={6}>
                <Text size="sm" fw={500}>
                  Pop-up image (optional)
                </Text>
                <Text size="xs" c="dimmed">
                  PNG or JPG. Phones show the phone image; without one they show the wide image.
                </Text>
                <Group gap="md" wrap="wrap">
                  <FileUpload
                    purpose="notice_image"
                    accept="image/png,image/jpeg"
                    value={f.popupImageWeb}
                    onChange={(file) => set({ popupImageWeb: file })}
                    label="Image for wide screens"
                  />
                  <FileUpload
                    purpose="notice_image"
                    accept="image/png,image/jpeg"
                    value={f.popupImageMobile}
                    onChange={(file) => set({ popupImageMobile: file })}
                    label="Image for phones"
                  />
                </Group>
              </Stack>
            ) : null}
          </>
        ) : (
          <Text size="sm" c="dimmed">
            This goes to the people who report to you.
          </Text>
        )}
        <Switch
          label="Ask people to confirm they have read it"
          description="You can see who has and hasn't confirmed."
          checked={f.requiresAck}
          onChange={(e) => set({ requiresAck: e.currentTarget.checked })}
        />
        <DateField
          label="Expiry (optional)"
          value={f.expiresOn}
          onChange={(v) => set({ expiresOn: v })}
          minDate={todayNpt()}
          maxDate={addDays(todayNpt(), 365)}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          {isHr ? (
            <Button
              variant="default"
              loading={busy === 'draft'}
              disabled={!!missing || !!busy}
              title={missing ?? undefined}
              onClick={() => save('draft')}
            >
              Save as draft
            </Button>
          ) : null}
          <Button
            loading={busy === 'published'}
            disabled={!!missing || !!busy}
            title={missing ?? undefined}
            onClick={() => save('published')}
          >
            {isHr ? 'Publish' : 'Post'}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** HR: the company values used to tag kudos, and an optional monthly kudos limit per person. */
export function ValuesManager({ opened, onClose }) {
  const [values, setValues] = useState([]);
  const [limit, setLimit] = useState('');
  const [review, setReview] = useState(false);
  const [presets, setPresets] = useState('');
  const [name, setName] = useState('');
  const [emoji, setEmoji] = useState('⭐');
  const [desc, setDesc] = useState('');
  const load = async () => {
    const r = await engage.values();
    setValues(r.values);
    setLimit(r.kudosMonthlyLimit ?? '');
    setReview(!!r.reviewCustomKudos);
    setPresets((r.kudosPresets ?? []).join('\n'));
  };
  useEffect(() => {
    if (opened) void load().catch((e) => toast.err(e));
  }, [opened]);
  return (
    <Modal opened={opened} onClose={onClose} title="Kudos settings" centered size="lg">
      <Stack>
        <Text size="sm" c="dimmed">
          Company values people can tag their kudos with. Hidden values stay on old kudos but can't be picked.
        </Text>
        <Stack gap={6}>
          {values.map((v) => (
            <Group key={v.id} justify="space-between" wrap="nowrap" className={v.active ? undefined : 'hj-quiet'}>
              <div style={{ minWidth: 0 }}>
                <Text size="sm" fw={500}>
                  {v.emoji} {v.name}
                </Text>
                {v.description ? (
                  <Text size="xs" c="dimmed" truncate>
                    {v.description}
                  </Text>
                ) : null}
              </div>
              <ActionIcon
                variant="subtle"
                color="gray"
                aria-label={v.active ? `Hide ${v.name}` : `Show ${v.name}`}
                onClick={async () => {
                  try {
                    await engage.updateValue(v.id, { active: !v.active });
                    await load();
                  } catch (e) {
                    toast.err(e);
                  }
                }}
              >
                {v.active ? <IconEye size={16} /> : <IconEyeOff size={16} />}
              </ActionIcon>
            </Group>
          ))}
        </Stack>
        <Group align="flex-end" gap="xs" wrap="wrap">
          <TextInput label="Emoji" w={70} maxLength={8} value={emoji} onChange={(e) => setEmoji(e.currentTarget.value)} />
          <TextInput
            label="New value"
            style={{ flex: 1, minWidth: 140 }}
            maxLength={40}
            value={name}
            onChange={(e) => setName(e.currentTarget.value)}
          />
          <TextInput
            label="Description"
            style={{ flex: 2, minWidth: 180 }}
            maxLength={200}
            value={desc}
            onChange={(e) => setDesc(e.currentTarget.value)}
          />
          <Button
            variant="default"
            disabled={!name.trim() || !emoji.trim()}
            onClick={async () => {
              try {
                await engage.createValue({ name: name.trim(), emoji: emoji.trim(), description: desc.trim() || null });
                setName('');
                setDesc('');
                await load();
              } catch (e) {
                toast.err(e);
              }
            }}
          >
            Add
          </Button>
        </Group>
        <Group align="flex-end" gap="xs">
          <NumberInput
            label="Kudos each person can give per month"
            description="Leave empty for no limit."
            min={1}
            max={100}
            w={280}
            value={limit}
            onChange={(v) => setLimit(typeof v === 'number' ? v : '')}
          />
          <Button
            variant="default"
            onClick={async () => {
              try {
                await engage.saveSettings({ kudosMonthlyLimit: limit === '' ? null : limit });
                toast.ok('Saved.');
              } catch (e) {
                toast.err(e);
              }
            }}
          >
            Save limit
          </Button>
        </Group>
        <Textarea
          label="Preset messages"
          description="One per line. People can pick one when they give kudos."
          autosize
          minRows={3}
          maxRows={10}
          value={presets}
          onChange={(e) => setPresets(e.currentTarget.value)}
        />
        <Group justify="space-between" align="flex-end">
          <Switch
            label="Review custom kudos"
            description="A message that is not a preset waits until HR publishes it."
            checked={review}
            onChange={(e) => setReview(e.currentTarget.checked)}
          />
          <Button
            variant="default"
            onClick={async () => {
              try {
                await engage.saveSettings({
                  reviewCustomKudos: review,
                  kudosPresets: presets
                    .split('\n')
                    .map((p) => p.trim())
                    .filter(Boolean),
                });
                toast.ok('Saved.');
              } catch (e) {
                toast.err(e);
              }
            }}
          >
            Save review settings
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
