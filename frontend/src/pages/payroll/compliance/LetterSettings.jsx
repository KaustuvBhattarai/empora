import { Button, Group, Modal, NumberInput, Select, Stack, Text, Textarea } from '@mantine/core';
import { useEffect, useState } from 'react';
import { compliance } from '../../../api/compliance';
import { toast } from '../../../lib/toast';

/** Rigo's salary certificate formats, in its words. */
export const CERTIFICATE_FORMATS = [
  { value: 'detail', label: 'Income Details' },
  { value: 'gross', label: 'Summary - Gross Pay Only' },
  { value: 'gross_net', label: 'Summary - Gross Pay & Net Pay' },
];

/**
 * Rigo's Letter Configuration: the top margin (room for pre-printed letterhead) and the footer text of the salary and tax
 * certificates, and the format employees get when they open their own salary certificate.
 */
export function LetterSettingsSheet({ opened, onClose, onSaved }) {
  const [v, setV] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!opened) return;
    setV(null);
    compliance
      .letterSettings()
      .then(setV)
      .catch((e) => toast.err(e));
  }, [opened]);
  const save = async () => {
    setBusy(true);
    try {
      const r = await compliance.saveLetterSettings({
        topMarginMm: Number(v.topMarginMm) || 0,
        footerText: v.footerText ?? '',
        defaultFormat: v.defaultFormat,
      });
      toast.ok('Letter settings saved.');
      onSaved?.(r);
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title="Letter settings" centered>
      {v ? (
        <Stack>
          <Text size="sm" c="dimmed">
            Used by the salary and tax certificates.
          </Text>
          <NumberInput
            label="Top margin (mm)"
            description="Leaves room for pre-printed letterhead."
            min={0}
            max={100}
            allowDecimal={false}
            value={v.topMarginMm}
            onChange={(n) => setV({ ...v, topMarginMm: n })}
          />
          <Textarea
            label="Footer text"
            autosize
            minRows={2}
            maxLength={500}
            value={v.footerText ?? ''}
            onChange={(e) => setV({ ...v, footerText: e.currentTarget.value })}
          />
          <Select
            label="Default salary certificate format"
            description="Employees get this format when they open their own salary certificate."
            data={CERTIFICATE_FORMATS}
            value={v.defaultFormat}
            onChange={(f) => f && setV({ ...v, defaultFormat: f })}
            allowDeselect={false}
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button loading={busy} onClick={() => void save()}>
              Save
            </Button>
          </Group>
        </Stack>
      ) : (
        <Text size="sm" c="dimmed">
          Loading…
        </Text>
      )}
    </Modal>
  );
}
