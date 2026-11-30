import { Button, FileButton, Group, Modal, Stack, Text, Textarea } from '@mantine/core';
import { IconDownload, IconFileUpload } from '@tabler/icons-react';
import { useState } from 'react';
import { payroll as payApi } from '../../api';
import { ApiError } from '../../api/client';
import { saveText } from '../../lib/table';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

/**
 * Rigo's Deemed Income Import (PS-20): a month's non-cash income for many employees from one CSV into this run, taxed
 * but never paid. Rigo's grid (a column per deemed head) or one row per amount; nothing is saved if any row is wrong.
 */
export function DeemedImport({ runId, opened, onClose, onDone }) {
  const comps = useQuery(() => payApi.components(), []);
  const heads = (comps.data?.components ?? []).filter((c) => c.type === 'deemed' && c.active !== false);
  const [csv, setCsv] = useState('');
  const [errors, setErrors] = useState([]);
  const [busy, setBusy] = useState(false);

  const pick = async (f) => {
    if (!f) return;
    setErrors([]);
    setCsv(await f.text());
  };
  const template = () =>
    saveText(
      'deemed-income-import.csv',
      `EIN,Name,${heads.map((h) => `"${String(h.name_en ?? h.code).replaceAll('"', '""')}"`).join(',')}\n`,
    );
  const run = async () => {
    setBusy(true);
    setErrors([]);
    try {
      const r = await payApi.deemedImport(runId, csv);
      toast.ok(
        `${r.imported} amount${r.imported === 1 ? '' : 's'} imported${r.cleared ? `, ${r.cleared} cleared` : ''}. Recalculate to apply them.`,
        'Deemed income imported',
      );
      setCsv('');
      onDone?.();
      onClose();
    } catch (e) {
      const d = e instanceof ApiError ? e.details : undefined;
      if (d?.errors?.length) setErrors(d.errors);
      else toast.err(e, 'Not imported');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal opened={opened} onClose={onClose} title="Deemed income import" size="xl" centered>
      <Stack>
        <Text size="sm" c="dimmed">
          Non-cash income for this month, such as a staff loan&apos;s benefit or a company flat: taxed, never paid. One row per employee by
          employee code (EIN), with a column per deemed head named by its code or name, or the columns emp_code, head, amount and note. An
          amount replaces what this run has for that head, 0 clears it and a blank cell leaves it. Nothing is saved if any row has an error.
        </Text>
        <Group gap="sm">
          <FileButton accept=".csv,text/csv" onChange={(f) => void pick(f)}>
            {(props) => (
              <Button {...props} variant="default" leftSection={<IconFileUpload size={16} stroke={1.6} />}>
                Choose CSV file
              </Button>
            )}
          </FileButton>
          <Button variant="subtle" leftSection={<IconDownload size={16} stroke={1.6} />} disabled={!heads.length} onClick={template}>
            Template
          </Button>
          {!comps.loading && !heads.length ? (
            <Text size="xs" c="dimmed">
              No deemed income head yet: add one under Salary structures.
            </Text>
          ) : null}
        </Group>
        <Textarea
          value={csv}
          onChange={(e) => setCsv(e.currentTarget.value)}
          autosize
          minRows={6}
          maxRows={16}
          styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)', fontSize: 12 } }}
        />
        {errors.length ? (
          <Stack gap={2}>
            {errors.slice(0, 12).map((x, i) => (
              <Text key={i} size="xs" c="red">
                Row {x.row}: {x.message}
              </Text>
            ))}
            {errors.length > 12 ? (
              <Text size="xs" c="red">
                and {errors.length - 12} more
              </Text>
            ) : null}
          </Stack>
        ) : null}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={csv.trim().split('\n').length < 2} onClick={run}>
            Import
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
