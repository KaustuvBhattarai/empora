import {
  ActionIcon,
  Anchor,
  Autocomplete,
  Button,
  Group,
  NumberInput,
  Paper,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { IconPaperclip, IconPlus, IconTrash } from '@tabler/icons-react';
import { recordFileUrl } from '../../api/people';
import { fmtAd } from '../../lib/format';
import {
  ADD_LABEL,
  BLANK,
  COUNTRIES,
  DURATION_UNITS,
  EMPTY_TEXT,
  MONTHS,
  PUBLICATION_TYPES,
  recordLine,
  SKILL_LEVELS,
} from '../../lib/backgroundRecords';
import { DateField } from '../BsDatePicker';
import { FileUpload } from '../FileUpload';

/** "Open file" for a record's attachment (education, skill, award). */
export function RecordFileLink({ employeeId, fileId }) {
  if (!fileId) return null;
  return (
    <Anchor href={recordFileUrl(employeeId, fileId)} target="_blank" rel="noreferrer" size="xs">
      <Group gap={4} component="span" wrap="nowrap" style={{ display: 'inline-flex' }}>
        <IconPaperclip size={12} stroke={1.6} />
        Open file
      </Group>
    </Anchor>
  );
}

/**
 * A record's file in a form: the one saved (kept unless removed) or a new upload. The upload's purpose ties it to the
 * person's records on save.
 */
export function RecordFileField({ employeeId, value, onChange }) {
  const saved = typeof value === 'string' ? value : null;
  if (saved) {
    return (
      <Group gap="xs">
        <RecordFileLink employeeId={employeeId} fileId={saved} />
        <Button size="compact-xs" variant="subtle" color="gray" onClick={() => onChange(null)}>
          Remove
        </Button>
      </Group>
    );
  }
  return <FileUpload purpose="profile_record" value={value} onChange={onChange} label="Upload document" />;
}

/** Read-only list of one background section. */
export function BackgroundView({ section, items, employeeId }) {
  if (!items.length)
    return (
      <Text size="sm" c="dimmed">
        {EMPTY_TEXT[section]}
      </Text>
    );
  return (
    <Stack gap="xs">
      {items.map((x, i) => {
        const line = recordLine(section, x, fmtAd);
        return (
          <div key={i}>
            <Text size="sm" fw={500}>
              {line.title}
            </Text>
            {line.detail ? (
              <Text size="xs" c="dimmed">
                {line.detail}
              </Text>
            ) : null}
            <RecordFileLink employeeId={employeeId} fileId={x.fileId} />
          </div>
        );
      })}
    </Stack>
  );
}

const num = (x) => (x === '' || x === null || x === undefined ? null : Number(x));

function Fields({ section, x, up, employeeId }) {
  const t = (k, lbl, extra = {}) => <TextInput label={lbl} value={x[k] ?? ''} onChange={(e) => up(k, e.currentTarget.value)} {...extra} />;
  const country = <Autocomplete label="Country" data={COUNTRIES} value={x.country ?? ''} onChange={(v) => up('country', v)} />;
  switch (section) {
    case 'references':
      return (
        <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs">
          {t('name', 'Person name', { required: true })}
          {t('organisation', 'Organisation')}
          {t('jobTitle', 'Job title')}
          {t('email', 'Email', { type: 'email' })}
          {t('phone', 'Phone')}
        </SimpleGrid>
      );
    case 'seminars':
      return (
        <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs">
          {t('organiser', 'Organiser', { required: true })}
          {country}
          {t('place', 'Place')}
          <Group grow gap="xs" align="flex-end">
            <NumberInput label="Duration" min={1} max={1000} value={x.duration ?? ''} onChange={(v) => up('duration', num(v))} />
            <Select label="Unit" data={DURATION_UNITS} value={x.durationUnit ?? null} onChange={(v) => up('durationUnit', v)} />
          </Group>
          <DateField label="From" value={x.fromDate ?? null} onChange={(v) => up('fromDate', v)} />
          <DateField label="To" value={x.toDate ?? null} onChange={(v) => up('toDate', v)} />
          <Textarea label="Note" autosize minRows={1} value={x.note ?? ''} onChange={(e) => up('note', e.currentTarget.value)} />
        </SimpleGrid>
      );
    case 'publications':
      return (
        <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs">
          <Select label="Publication type" data={PUBLICATION_TYPES} value={x.type ?? null} onChange={(v) => up('type', v)} />
          {t('name', 'Publication name', { required: true })}
          {t('publisher', 'Publisher')}
          {country}
          <NumberInput label="Year" min={1950} max={2200} value={x.year ?? ''} onChange={(v) => up('year', num(v))} />
        </SimpleGrid>
      );
    case 'activities':
      return (
        <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs">
          {t('name', 'Activity name', { required: true })}
          <Select label="Skill level" clearable data={SKILL_LEVELS} value={x.level ?? null} onChange={(v) => up('level', v)} />
          <Textarea label="Note" autosize minRows={1} value={x.note ?? ''} onChange={(e) => up('note', e.currentTarget.value)} />
        </SimpleGrid>
      );
    case 'awards':
      return (
        <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs">
          {t('name', 'Award name', { required: true })}
          {t('givenBy', 'Award given by')}
          <Select label="Month" clearable data={MONTHS} value={x.month ? String(x.month) : null} onChange={(v) => up('month', num(v))} />
          <NumberInput label="Year" min={1950} max={2200} value={x.year ?? ''} onChange={(v) => up('year', num(v))} />
          <NumberInput
            label="Cash prize (if any)"
            min={0}
            thousandSeparator=","
            value={x.cashPrize ?? ''}
            onChange={(v) => up('cashPrize', num(v))}
          />
          <Textarea label="Note" autosize minRows={1} value={x.note ?? ''} onChange={(e) => up('note', e.currentTarget.value)} />
          <RecordFileField employeeId={employeeId} value={x.fileId ?? null} onChange={(f) => up('fileId', f)} />
        </SimpleGrid>
      );
    default:
      return null;
  }
}

/** The edit form of one background section: a list of records, each removable. */
export function BackgroundForm({ section, value, onChange, employeeId }) {
  const items = value.items ?? [];
  const set = (list) => onChange({ ...value, items: list });
  return (
    <Stack gap="sm">
      {items.map((x, i) => (
        <Paper key={i} withBorder p="sm">
          <Group justify="flex-end" mb={-8}>
            <ActionIcon variant="subtle" color="red" size="sm" onClick={() => set(items.filter((_, j) => j !== i))} aria-label="Remove">
              <IconTrash size={14} stroke={1.6} />
            </ActionIcon>
          </Group>
          <Fields
            section={section}
            x={x}
            employeeId={employeeId}
            up={(k, v) => set(items.map((y, j) => (j === i ? { ...y, [k]: v } : y)))}
          />
        </Paper>
      ))}
      {items.length < 30 ? (
        <Button
          variant="default"
          size="xs"
          leftSection={<IconPlus size={16} stroke={1.6} />}
          onClick={() => set([...items, { ...BLANK[section] }])}
          style={{ alignSelf: 'flex-start' }}
        >
          {ADD_LABEL[section]}
        </Button>
      ) : null}
    </Stack>
  );
}

/** A record's file as the server takes it: the saved id, a new upload's id, or nothing. */
export const fileIdOf = (f) => (f && typeof f === 'object' ? f.id : (f ?? null));
