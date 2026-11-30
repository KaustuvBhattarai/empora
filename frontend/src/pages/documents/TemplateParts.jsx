import {
  ActionIcon,
  Button,
  Checkbox,
  Code,
  Group,
  NumberInput,
  Paper,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Textarea,
  TextInput,
  Tooltip,
  UnstyledButton,
} from '@mantine/core';
import { IconPlus, IconTrash } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { documents as docsApi } from '../../api/documents';
import { DateField } from '../../components/BsDatePicker';
import { ErrorState, LoadingState } from '../../components/feedback';
import { DEFAULT_MARGINS, INPUT_TYPES, inputKey, ORIENTATIONS, PAGE_SIZES } from '../../lib/letterTemplates';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const ICON = { size: 16, stroke: 1.6 };
const SIDES = [
  ['top', 'Top'],
  ['right', 'Right'],
  ['bottom', 'Bottom'],
  ['left', 'Left'],
];

/** RigoHR's Page menu: paper size, orientation and margins (mm). */
export function PageFields({ form, setForm }) {
  const m = form.margins ?? DEFAULT_MARGINS;
  return (
    <SimpleGrid cols={{ base: 2, sm: 6 }} spacing="xs">
      <Select
        label="Page"
        data={PAGE_SIZES}
        value={form.pageSize}
        allowDeselect={false}
        onChange={(v) => v && setForm({ ...form, pageSize: v })}
      />
      <Select
        label="Orientation"
        data={ORIENTATIONS}
        value={form.orientation}
        allowDeselect={false}
        onChange={(v) => v && setForm({ ...form, orientation: v })}
      />
      {SIDES.map(([k, label]) => (
        <NumberInput
          key={k}
          label={`${label} (mm)`}
          min={0}
          max={60}
          clampBehavior="strict"
          allowDecimal={false}
          value={m[k]}
          onChange={(v) => setForm({ ...form, margins: { ...m, [k]: Number(v) || 0 } })}
        />
      ))}
    </SimpleGrid>
  );
}

/** The template's custom inputs (RigoHR: Letter Number, Number, Short Text, Long Text, Date, Date in BS). */
export function InputsTable({ inputs, onChange }) {
  const rows = inputs ?? [];
  const set = (i, patch) =>
    onChange(rows.map((r, j) => (j === i ? { ...r, ...patch, ...(r.saved ? {} : { key: inputKey(patch.label ?? r.label) }) } : r)));
  return (
    <Stack gap={6}>
      <Group justify="space-between">
        <Text size="sm" fw={500}>
          Inputs asked for when issuing
        </Text>
        <Button
          size="compact-sm"
          variant="subtle"
          leftSection={<IconPlus size={14} />}
          onClick={() => onChange([...rows, { key: '', label: '', type: 'short_text', required: false }])}
          disabled={rows.length >= 20}
        >
          Add input
        </Button>
      </Group>
      {rows.length ? (
        <Table.ScrollContainer minWidth={520}>
          <Table fz="sm" verticalSpacing={4} aria-label="Custom inputs">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Name</Table.Th>
                <Table.Th>Type</Table.Th>
                <Table.Th>Required</Table.Th>
                <Table.Th>Placeholder</Table.Th>
                <Table.Th aria-label="Remove" />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {rows.map((r, i) => (
                <Table.Tr key={r.saved ? r.key : `new-${i}`}>
                  <Table.Td>
                    <TextInput
                      size="xs"
                      aria-label="Input name"
                      maxLength={60}
                      value={r.label}
                      onChange={(e) => set(i, { label: e.currentTarget.value })}
                    />
                  </Table.Td>
                  <Table.Td>
                    <Select
                      size="xs"
                      aria-label="Input type"
                      data={INPUT_TYPES}
                      value={r.type}
                      allowDeselect={false}
                      onChange={(v) => v && set(i, { type: v })}
                    />
                  </Table.Td>
                  <Table.Td>
                    <Checkbox
                      aria-label="Required"
                      checked={!!r.required}
                      onChange={(e) => set(i, { required: e.currentTarget.checked })}
                    />
                  </Table.Td>
                  <Table.Td>{r.key ? <Code fz={11}>{`{{input.${r.key}}}`}</Code> : '—'}</Table.Td>
                  <Table.Td>
                    <ActionIcon
                      variant="subtle"
                      color="gray"
                      aria-label={`Remove ${r.label || 'input'}`}
                      onClick={() => onChange(rows.filter((_, j) => j !== i))}
                    >
                      <IconTrash {...ICON} />
                    </ActionIcon>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      ) : (
        <Text size="xs" c="dimmed">
          None. Add one for a value HR types when issuing, such as a board meeting date.
        </Text>
      )}
    </Stack>
  );
}

/** The placeholders by group (RigoHR's placeholder panel); a click puts one where the cursor is. */
export function PlaceholderPanel({ groups, onInsert }) {
  const [group, setGroup] = useState(null);
  const shown = groups.find((g) => g.group === group) ?? groups[0];
  return (
    <div>
      <Group justify="space-between" mb={6} align="flex-end">
        <Text size="sm" fw={500}>
          Insert a detail
        </Text>
        <Select
          size="xs"
          w={200}
          aria-label="Placeholder group"
          data={groups.map((g) => ({ value: g.group, label: g.label }))}
          value={shown?.group ?? null}
          allowDeselect={false}
          onChange={setGroup}
        />
      </Group>
      <ScrollArea.Autosize mah={150}>
        <Group gap={6}>
          {(shown?.placeholders ?? []).map((p) => (
            <Tooltip key={p.key} label={p.label} withinPortal>
              <UnstyledButton onClick={() => onInsert(p.key)}>
                <Code fz={11}>{`{{${p.key}}}`}</Code>
              </UnstyledButton>
            </Tooltip>
          ))}
        </Group>
      </ScrollArea.Autosize>
    </div>
  );
}

/** One custom input on the Issue form, by its type; a Date is picked in the AD calendar, a Date in BS in the BS one. */
export function InputField({ def, value, onChange }) {
  const common = { label: def.label, required: !!def.required };
  if (def.type === 'long_text')
    return (
      <Textarea {...common} autosize minRows={2} maxLength={2000} value={value ?? ''} onChange={(e) => onChange(e.currentTarget.value)} />
    );
  if (def.type === 'number') return <NumberInput {...common} value={value ?? ''} onChange={(v) => onChange(v === '' ? '' : String(v))} />;
  if (def.type === 'bs_date') return <DateField {...common} value={value || null} onChange={(v) => onChange(v ?? '')} />;
  if (def.type === 'date') return <DateField {...common} calendar="ad" value={value || null} onChange={(v) => onChange(v ?? '')} />;
  return (
    <TextInput
      {...common}
      maxLength={def.type === 'letter_number' ? 60 : 200}
      value={value ?? ''}
      onChange={(e) => onChange(e.currentTarget.value)}
    />
  );
}

/** RigoHR's Custom Placeholders: fixed values HR sets once and uses in any letter as {{custom.<key>}}. */
export function CustomPlaceholdersCard({ onSaved }) {
  const q = useQuery(() => docsApi.customPlaceholders(), []);
  const [rows, setRows] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (q.data) setRows(q.data.items.map((r) => ({ ...r, saved: true })));
  }, [q.data]);
  if (q.error) return <ErrorState title="Could not load the custom placeholders" error={q.error} onRetry={() => void q.reload()} />;
  if (!rows) return <LoadingState label="Loading the custom placeholders" lines={2} />;
  const set = (i, patch) =>
    setRows(rows.map((r, j) => (j === i ? { ...r, ...patch, ...(r.saved ? {} : { key: inputKey(patch.label ?? r.label) }) } : r)));
  const save = async () => {
    setBusy(true);
    try {
      const items = rows.filter((r) => r.key && r.label.trim()).map((r) => ({ key: r.key, label: r.label.trim(), value: r.value ?? '' }));
      const r = await docsApi.saveCustomPlaceholders(items);
      setRows(r.items.map((x) => ({ ...x, saved: true })));
      toast.ok('Custom placeholders saved.');
      onSaved?.();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Paper withBorder radius="lg" p="md">
      <Group justify="space-between" mb={4}>
        <Text fw={600}>Custom placeholders</Text>
        <Button
          size="compact-sm"
          variant="subtle"
          leftSection={<IconPlus size={14} />}
          onClick={() => setRows([...rows, { key: '', label: '', value: '' }])}
        >
          Add
        </Button>
      </Group>
      <Text size="xs" c="dimmed" mb="sm">
        Fixed values for every letter, such as the chief executive’s name. Use them as {'{{custom.…}}'} in any template.
      </Text>
      <Stack gap={6}>
        {rows.map((r, i) => (
          <Group key={r.saved ? r.key : `new-${i}`} gap="xs" wrap="nowrap" align="flex-end">
            <TextInput
              size="xs"
              label={i === 0 ? 'Name' : undefined}
              aria-label="Name"
              maxLength={60}
              value={r.label}
              onChange={(e) => set(i, { label: e.currentTarget.value })}
              w={180}
            />
            <TextInput
              size="xs"
              label={i === 0 ? 'Value' : undefined}
              aria-label="Value"
              maxLength={500}
              value={r.value}
              onChange={(e) => set(i, { value: e.currentTarget.value })}
              style={{ flex: 1 }}
            />
            <Code fz={11} mb={6} visibleFrom="sm">
              {r.key ? `{{custom.${r.key}}}` : '—'}
            </Code>
            <ActionIcon
              variant="subtle"
              color="gray"
              mb={2}
              aria-label={`Remove ${r.label || 'placeholder'}`}
              onClick={() => setRows(rows.filter((_, j) => j !== i))}
            >
              <IconTrash {...ICON} />
            </ActionIcon>
          </Group>
        ))}
        {!rows.length ? (
          <Text size="xs" c="dimmed">
            None yet.
          </Text>
        ) : null}
        <Group justify="flex-end">
          <Button size="sm" loading={busy} onClick={() => void save()}>
            Save
          </Button>
        </Group>
      </Stack>
    </Paper>
  );
}
