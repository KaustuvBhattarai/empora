import { Button, Checkbox, Group, List, Modal, Paper, ScrollArea, SegmentedControl, Stack, Text } from '@mantine/core';
import { IconPrinter } from '@tabler/icons-react';
import { useState } from 'react';
import { biometrics as bioApi } from '../api';
import { toast } from '../lib/toast';
import { FileUpload } from './FileUpload';

const MODALITIES = [
  { value: 'face', label: 'Face' },
  { value: 'fingerprint', label: 'Fingerprint' },
];

/** How a consent was given (consent_record.method). */
export const CONSENT_METHOD = {
  self: 'Given by the employee in Hajiri',
  paper: 'Signed paper form',
  legacy: 'Recorded by HR before signed forms were required',
};

function Section({ title, items }) {
  return (
    <div>
      <Text size="sm" fw={600}>
        {title}
      </Text>
      <List size="sm" mt={4} spacing={2}>
        {items.map((s) => (
          <List.Item key={s}>{s}</List.Item>
        ))}
      </List>
    </div>
  );
}

const TITLES = {
  en: {
    heading: 'Biometric attendance: privacy notice',
    stored: 'Stored',
    notStored: 'Never stored',
    access: 'Who can see it',
    retention: 'How long it is kept',
  },
  ne: {
    heading: 'बायोमेट्रिक हाजिरी: गोपनीयता सूचना',
    stored: 'राखिने',
    notStored: 'कहिल्यै नराखिने',
    access: 'कसले हेर्न सक्छ',
    retention: 'कति समय राखिन्छ',
  },
};

/** A printable copy of the notice in both languages, with a signature block, for the paper consent form. Built
 * with textContent only, in a window of its own, so nothing in the notice is read as markup. */
function printNotice(notice) {
  const w = window.open('', '_blank');
  if (!w) {
    toast.err(new Error('Allow pop-ups for Hajiri to print the notice.'));
    return;
  }
  const d = w.document;
  d.title = `Biometric consent form, notice ${notice.version}`;
  const add = (tag, text, parent = d.body) => {
    const el = d.createElement(tag);
    if (text) el.textContent = text;
    parent.append(el);
    return el;
  };
  for (const lang of ['en', 'ne']) {
    const t = (v) => v?.[lang] ?? v?.en ?? '';
    add('h2', TITLES[lang].heading);
    for (const key of ['stored', 'notStored', 'access']) {
      add('h3', TITLES[lang][key]);
      const ul = add('ul');
      (t(notice[key]) || []).forEach((s) => add('li', s, ul));
    }
    add('h3', TITLES[lang].retention);
    const ul = add('ul');
    Object.values(notice.retention ?? {}).forEach((v) => add('li', t(v), ul));
    add('p', t(notice.withdraw));
    add('p', t(notice.legalBasis));
  }
  add('p', `Notice version ${notice.version}`);
  add('p', 'Employee name: ______________________________   Employee code: ____________');
  add('p', 'I have read this notice and agree that Hajiri stores my   [ ] face   [ ] fingerprint   template for attendance.');
  add('p', 'Signature: ______________________________   Date: ____________');
  w.print();
}

/** The biometric privacy notice as the server serves it (GET /biometrics/transparency), in English or Nepali. */
export function BiometricNotice({ notice }) {
  const [lang, setLang] = useState('en');
  const t = (v) => v?.[lang] ?? v?.en;
  const T = TITLES[lang];
  return (
    <Paper withBorder p="md">
      <Stack gap="sm">
        <SegmentedControl
          size="xs"
          value={lang}
          onChange={setLang}
          data={[
            { value: 'en', label: 'English' },
            { value: 'ne', label: 'नेपाली' },
          ]}
          style={{ alignSelf: 'flex-start' }}
        />
        <ScrollArea.Autosize mah={280} type="auto">
          <Stack gap="sm">
            <Section title={T.stored} items={t(notice.stored) ?? []} />
            <Section title={T.notStored} items={t(notice.notStored) ?? []} />
            <Section title={T.access} items={t(notice.access) ?? []} />
            <Section title={T.retention} items={Object.values(notice.retention ?? {}).map(t)} />
            <Text size="sm">{t(notice.withdraw)}</Text>
            <Text size="xs" c="dimmed">
              {t(notice.legalBasis)}. Notice version {notice.version}.
            </Text>
          </Stack>
        </ScrollArea.Autosize>
      </Stack>
    </Paper>
  );
}

/**
 * Record biometric consent against the notice the server shows now (SEC-C-07). With `paper`, HR records a form the
 * employee signed and attaches its scan; otherwise the employee gives consent themselves after reading the notice.
 * `onNoticeChanged` runs when the notice changed while the dialog was open, so the page can load the new one.
 */
export function BiometricConsentModal({ opened, onClose, employeeId, notice, paper = false, onRecorded, onNoticeChanged }) {
  const [modality, setModality] = useState('face');
  const [agreed, setAgreed] = useState(false);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const close = () => {
    setAgreed(false);
    setForm(null);
    onClose();
  };
  const submit = async () => {
    setBusy(true);
    try {
      await bioApi.consent({
        employeeId,
        modality,
        noticeVersion: notice.version,
        ...(paper ? { formFileId: form.id } : {}),
      });
      toast.ok('Consent recorded.');
      close();
      await onRecorded?.();
    } catch (e) {
      toast.err(e, 'Could not record consent');
      if (e?.status === 409) {
        setAgreed(false);
        await onNoticeChanged?.();
      }
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={close} title={paper ? 'Record a signed consent form' : 'Give biometric consent'} size="lg" centered>
      {notice ? (
        <Stack>
          <SegmentedControl value={modality} onChange={setModality} data={MODALITIES} />
          {paper ? (
            <Group justify="space-between" wrap="nowrap" align="flex-start">
              <Text size="sm" c="dimmed">
                Print the notice for the employee to read and sign, then attach a scan or photo of the signed page. The consent cites notice
                version {notice.version}. Employees can also give consent themselves under My data and privacy.
              </Text>
              <Button variant="default" size="xs" leftSection={<IconPrinter size={14} stroke={1.6} />} onClick={() => printNotice(notice)}>
                Print notice
              </Button>
            </Group>
          ) : null}
          <BiometricNotice notice={notice} />
          {paper ? (
            <FileUpload purpose="consent_form" value={form} onChange={setForm} label="Attach the signed form" />
          ) : (
            <Checkbox
              checked={agreed}
              onChange={(e) => setAgreed(e.currentTarget.checked)}
              label={`I have read this notice and agree that Hajiri stores my ${modality} template for attendance. I can withdraw at any time.`}
            />
          )}
          <Button onClick={submit} loading={busy} disabled={paper ? !form : !agreed} style={{ alignSelf: 'flex-end' }}>
            {paper ? 'Record consent' : 'Give consent'}
          </Button>
        </Stack>
      ) : (
        <Text size="sm" c="dimmed">
          The privacy notice could not be loaded. Try again in a moment.
        </Text>
      )}
    </Modal>
  );
}
