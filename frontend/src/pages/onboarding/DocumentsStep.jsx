import { Button, FileButton, Group, Paper, Stack, Text } from '@mantine/core';
import { IconArrowLeft, IconArrowRight, IconCamera, IconPaperclip } from '@tabler/icons-react';
import { useState } from 'react';
import { documents as docsApi } from '../../api/documents';
import { FILE_ACCEPT, uploadFile } from '../../api/files';
import { onboarding as api } from '../../api/people';
import { DateField } from '../../components/BsDatePicker';
import { StatusBadge } from '../../components/StatusBadge';
import { toast } from '../../lib/toast';
import { ITEM_STATE, missingMessage } from './onboardingSteps';

const LONGEST_SIDE = 2400;

/** A phone photo of a document is often larger than the 4 MB upload limit: draw it again at most 2400 px wide. */
export async function shrinkImage(file) {
  if (!file.type.startsWith('image/') || file.size < 1.5 * 1024 * 1024) return file;
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise((resolve, reject) => {
      const i = new Image();
      i.onload = () => resolve(i);
      i.onerror = () => reject(new Error('That file is not a photo we can read.'));
      i.src = url;
    });
    const scale = Math.min(1, LONGEST_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(img.naturalWidth * scale);
    canvas.height = Math.round(img.naturalHeight * scale);
    canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve, reject) =>
      canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('The photo could not be processed.'))), 'image/jpeg', 0.85),
    );
    return new File([blob], file.name.replace(/\.\w+$/, '') + '.jpg', { type: 'image/jpeg' });
  } finally {
    URL.revokeObjectURL(url);
  }
}

/** One required document: upload a file, or take a photo of it with the phone's camera. */
function DocumentRow({ doc, employeeId, onDone }) {
  const [expiry, setExpiry] = useState(null);
  const [busy, setBusy] = useState(false);
  const m = ITEM_STATE[doc.state] ?? ITEM_STATE.missing;
  const pick = async (file) => {
    if (!file) return;
    if (doc.expiryRequired && !expiry) {
      toast.err(new Error(`Enter the expiry date of your ${doc.name.toLowerCase()} first.`));
      return;
    }
    setBusy(true);
    try {
      const f = await uploadFile(await shrinkImage(file), 'employee_document');
      await docsApi.add(employeeId, {
        categoryId: doc.categoryId,
        title: doc.name,
        fileId: f.id,
        ...(expiry ? { expiryDate: expiry } : {}),
      });
      toast.ok(`${doc.name} uploaded.`);
      await onDone();
    } catch (e) {
      toast.err(e, 'Upload failed');
    } finally {
      setBusy(false);
    }
  };
  const missing = doc.state === 'missing';
  return (
    <Paper withBorder p="md" radius="md">
      <Stack gap="sm">
        <Group justify="space-between" wrap="nowrap" gap="sm">
          <Text fw={500}>{doc.name}</Text>
          <StatusBadge label={m.label} tone={m.tone} />
        </Group>
        {missing ? (
          <>
            {doc.expiryRequired ? <DateField label="Expiry date" value={expiry} onChange={setExpiry} required /> : null}
            <Group gap="xs" grow>
              <FileButton accept="image/*" capture="environment" onChange={(f) => void pick(f)}>
                {(props) => (
                  <Button {...props} variant="default" loading={busy} leftSection={<IconCamera size={16} stroke={1.6} />}>
                    Take a photo
                  </Button>
                )}
              </FileButton>
              <FileButton accept={FILE_ACCEPT} onChange={(f) => void pick(f)}>
                {(props) => (
                  <Button {...props} variant="default" disabled={busy} leftSection={<IconPaperclip size={16} stroke={1.6} />}>
                    Choose a file
                  </Button>
                )}
              </FileButton>
            </Group>
          </>
        ) : null}
      </Stack>
    </Paper>
  );
}

/** The documents HR requires: each uploads at once (HR sees them when the onboarding is submitted). */
export function DocumentsStep({ s, onChanged, onBack, onNext }) {
  const reload = async () => onChanged(await api.mine());
  const left = s.documents.filter((d) => d.state === 'missing').length;
  return (
    <Stack gap="md">
      <Text size="sm" c="dimmed">
        A clear photo or scan of each page: PDF, JPEG or PNG, up to 4 MB.
      </Text>
      {s.documents.map((d) => (
        <DocumentRow key={d.categoryId} doc={d} employeeId={s.employee.id} onDone={reload} />
      ))}
      <Group justify="space-between" mt="md">
        <Button variant="subtle" color="gray" leftSection={<IconArrowLeft size={16} stroke={1.6} />} onClick={onBack}>
          Back
        </Button>
        <Button rightSection={<IconArrowRight size={16} stroke={1.6} />} onClick={onNext} disabled={left > 0}>
          Continue
        </Button>
      </Group>
      {left ? (
        <Text size="sm" c="dimmed" ta="right">
          {missingMessage(
            s.documents.filter((d) => d.state === 'missing').map((d) => ({ label: d.name })),
            'Upload',
          )}
        </Text>
      ) : null}
    </Stack>
  );
}
