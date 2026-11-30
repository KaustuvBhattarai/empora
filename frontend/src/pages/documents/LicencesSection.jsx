import { Button, Group, SegmentedControl, Select, Stack, Switch, Text, TextInput } from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { IconList, IconPlus, IconSearch } from '@tabler/icons-react';
import { useState } from 'react';
import { documents } from '../../api/documents';
import { DataTable } from '../../components/DataTable';
import { Drawer } from '../../components/Panel';
import { licenceColumns, useLicenceEditing } from '../../components/profile/ProfessionalLicences';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const ICON = { size: 16, stroke: 1.6 };
const WHEN = [
  { value: '', label: 'All' },
  { value: '30', label: 'Expiring in 30 days' },
  { value: '0', label: 'Expired' },
];

/** Rigo's licence master: the licences people can hold. Added, renamed and switched off; never removed. */
function LicenceList({ types, onClose, onChanged }) {
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const add = async () => {
    setBusy(true);
    try {
      await documents.createLicenceType({ name: name.trim() });
      setName('');
      onChanged();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const save = async (t, patch) => {
    try {
      await documents.updateLicenceType(t.id, patch);
      onChanged();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Drawer opened onClose={onClose} title="Licence list" size="md">
      <Stack gap="md">
        <Group align="flex-end" wrap="nowrap">
          <TextInput
            label="New licence"
            placeholder="e.g. Nepal Engineering Council"
            maxLength={120}
            value={name}
            onChange={(e) => setName(e.currentTarget.value)}
            style={{ flex: 1 }}
          />
          <Button loading={busy} disabled={!name.trim()} onClick={() => void add()}>
            Add
          </Button>
        </Group>
        {types.length ? (
          <Stack gap="xs">
            {types.map((t) => (
              <Group key={t.id} justify="space-between" wrap="nowrap">
                <TextInput
                  aria-label="Licence name"
                  defaultValue={t.name}
                  maxLength={120}
                  onBlur={(e) => {
                    const v = e.currentTarget.value.trim();
                    if (v && v !== t.name) void save(t, { name: v });
                  }}
                  style={{ flex: 1 }}
                />
                <Switch size="sm" label="In use" checked={t.active} onChange={(e) => void save(t, { active: e.currentTarget.checked })} />
              </Group>
            ))}
          </Stack>
        ) : (
          <Text size="sm" c="dimmed">
            No licences on the list yet.
          </Text>
        )}
      </Stack>
    </Drawer>
  );
}

/** Documents & letters → Licences: Rigo's Professional Licence Register, with the licence list. */
export function LicencesSection() {
  const [f, setFilters] = useUrlFilters({ type: '', when: '' });
  const [text, setText] = useState('');
  const [search] = useDebouncedValue(text.trim(), 300);
  const query = { ...(search ? { q: search } : {}), ...(f.type ? { typeId: f.type } : {}), ...(f.when ? { expiring: f.when } : {}) };
  const q = useQuery(() => documents.licences(query), [search, f.type, f.when]);
  const ed = useLicenceEditing(q.reload);
  const [listOpen, setListOpen] = useState(false);
  const types = ed.types.data?.types ?? [];
  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="wrap" gap="sm">
        <Group gap="sm" wrap="wrap">
          <TextInput
            leftSection={<IconSearch {...ICON} />}
            placeholder="Search employee, code or number"
            value={text}
            onChange={(e) => setText(e.currentTarget.value)}
            w={260}
          />
          <Select
            placeholder="Every licence"
            clearable
            data={types.map((t) => ({ value: t.id, label: t.name }))}
            value={f.type || null}
            onChange={(v) => setFilters({ type: v ?? '' })}
            w={220}
          />
          <SegmentedControl data={WHEN} value={f.when} onChange={(v) => setFilters({ when: v })} />
        </Group>
        <Group gap="sm">
          <Button variant="default" leftSection={<IconList {...ICON} />} onClick={() => setListOpen(true)}>
            Licence list
          </Button>
          <Button leftSection={<IconPlus {...ICON} />} onClick={() => ed.setEditing('new')} disabled={!types.length}>
            Add licence
          </Button>
        </Group>
      </Group>
      <DataTable
        rows={q.data?.licences ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        exportCsv={{ filename: 'professional-licence-register' }}
        emptyTitle={types.length ? 'No licences match' : 'Start with the licence list'}
        emptyHint={
          types.length
            ? 'Licences added to employee records appear here with their expiry.'
            : 'Add the licences people hold, such as a council registration, then record each person’s licence.'
        }
        columns={licenceColumns({ who: true, canEdit: true, onEdit: ed.setEditing, onRemove: ed.setRemoving })}
      />
      {ed.dialogs(null)}
      {listOpen ? <LicenceList types={types} onClose={() => setListOpen(false)} onChanged={() => void ed.types.reload()} /> : null}
    </Stack>
  );
}
