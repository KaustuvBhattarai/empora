import { Button, Drawer, Group, Select, Stack, Switch, Tabs, Text, Textarea, TextInput } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { workforce } from '../../api/workforce';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { PageHeader } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const ICON = { size: 16, stroke: 1.6 };
const blankToNull = (v) => (typeof v === 'string' && v.trim() === '' ? null : v);

/** A drawer with the form of one row (the inputs are its children). */
function EditDrawer({ title, draft, setDraft, onSave, busy, children }) {
  return (
    <Drawer opened={!!draft} onClose={() => setDraft(null)} position="right" size="md" title={title}>
      {draft ? (
        <Stack gap="md">
          {children}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setDraft(null)}>
              Cancel
            </Button>
            <Button onClick={onSave} loading={busy}>
              Save
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Drawer>
  );
}

function CostCentresTab() {
  const q = useQuery(() => workforce.costCentres(), []);
  const [draft, setDraft] = useState(null);
  const [del, setDel] = useState(null);
  const [busy, setBusy] = useState(false);
  const rows = q.data?.costCentres ?? [];
  const set = (k, v) => setDraft((d) => d && { ...d, [k]: v });
  const open = (c) =>
    setDraft(
      c
        ? {
            id: c.id,
            code: c.code,
            nameEn: c.name_en,
            nameNe: c.name_ne ?? '',
            parentId: c.parent_id,
            active: c.active,
            note: c.note ?? '',
          }
        : { code: '', nameEn: '', nameNe: '', parentId: null, active: true, note: '' },
    );
  const save = async () => {
    setBusy(true);
    try {
      const { id, ...rest } = draft;
      const body = { ...rest, nameNe: blankToNull(rest.nameNe), note: blankToNull(rest.note) };
      if (id) await workforce.updateCostCentre(id, body);
      else await workforce.createCostCentre(body);
      toast.ok('Saved.');
      setDraft(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const byId = Object.fromEntries(rows.map((c) => [c.id, c]));
  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="wrap">
        <Text size="sm" c="dimmed" maw={640}>
          Labour cost is totalled by cost centre. A unit in Org structure gives its people a default; an employee&apos;s own placement wins
          over it.
        </Text>
        <Button size="xs" leftSection={<IconPlus {...ICON} />} onClick={() => open(null)}>
          New cost centre
        </Button>
      </Group>
      <DataTable
        rows={rows}
        rowKey={(c) => c.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        onRowClick={(c) => open(c)}
        rowLabel={(c) => `Edit ${c.code}`}
        emptyTitle="No cost centres yet"
        emptyHint="Add one per plant, line or service department, then set them on units in Org structure."
        columns={[
          {
            key: 'code',
            header: 'Code',
            render: (c) => (
              <Text ff="monospace" size="sm">
                {c.code}
              </Text>
            ),
          },
          { key: 'name', header: 'Name', render: (c) => c.name_en },
          { key: 'parent', header: 'Part of', render: (c) => (c.parent_id ? (byId[c.parent_id]?.code ?? '—') : '—') },
          { key: 'units', header: 'Units', align: 'right', render: (c) => c.units },
          { key: 'people', header: 'People (own)', align: 'right', render: (c) => c.people },
          {
            key: 'active',
            header: 'Status',
            render: (c) => <StatusPill tone={c.active ? 'success' : 'neutral'}>{c.active ? 'Active' : 'Inactive'}</StatusPill>,
          },
          {
            key: 'actions',
            render: (c) => (
              <Button size="compact-xs" variant="subtle" color="red" onClick={() => setDel(c)}>
                Delete
              </Button>
            ),
          },
        ]}
      />
      <EditDrawer title={draft?.id ? 'Edit cost centre' : 'New cost centre'} draft={draft} setDraft={setDraft} onSave={save} busy={busy}>
        {draft ? (
          <>
            <TextInput
              label="Code"
              required
              maxLength={20}
              value={draft.code}
              onChange={(e) => set('code', e.currentTarget.value.toUpperCase())}
            />
            <TextInput label="Name" required value={draft.nameEn} onChange={(e) => set('nameEn', e.currentTarget.value)} />
            <TextInput label="Name in Nepali" value={draft.nameNe} onChange={(e) => set('nameNe', e.currentTarget.value)} />
            <Select
              label="Part of"
              placeholder="Top level"
              clearable
              searchable
              value={draft.parentId}
              onChange={(v) => set('parentId', v)}
              data={rows.filter((c) => c.id !== draft.id).map((c) => ({ value: c.id, label: `${c.code} · ${c.name_en}` }))}
            />
            <Textarea label="Note" autosize minRows={2} value={draft.note} onChange={(e) => set('note', e.currentTarget.value)} />
            <Switch
              label="Active"
              description="Inactive cost centres stay on history but cannot be given to units or people."
              checked={draft.active}
              onChange={(e) => set('active', e.currentTarget.checked)}
            />
          </>
        ) : null}
      </EditDrawer>
      <ConfirmDialog
        opened={!!del}
        title="Delete cost centre"
        message={del ? `Delete ${del.code}? A cost centre that is or was in use cannot be deleted; make it inactive instead.` : ''}
        confirmLabel="Delete"
        onClose={() => setDel(null)}
        onConfirm={async () => {
          try {
            await workforce.deleteCostCentre(del.id);
            toast.ok('Deleted.');
            await q.reload();
          } catch (e) {
            toast.err(e, 'Not deleted');
          } finally {
            setDel(null);
          }
        }}
      />
    </Stack>
  );
}

const TABS = [{ value: 'cost-centres', label: 'Cost centres', element: <CostCentresTab /> }];

/** HR: the lists the industrial workforce is described with (docs/industrial-baseline.md). */
export default function WorkforceSetupPage() {
  const [f, setFilters] = useUrlFilters({ tab: TABS[0].value });
  const tab = TABS.some((t) => t.value === f.tab) ? f.tab : TABS[0].value;
  return (
    <Stack gap="lg">
      <PageHeader
        title="Workforce setup"
        subtitle="Cost centres, worker categories and labour suppliers for plants and production lines."
      />
      <Tabs value={tab} onChange={(v) => setFilters({ tab: v })} keepMounted={false}>
        <Tabs.List>
          {TABS.map((t) => (
            <Tabs.Tab key={t.value} value={t.value}>
              {t.label}
            </Tabs.Tab>
          ))}
        </Tabs.List>
        {TABS.map((t) => (
          <Tabs.Panel key={t.value} value={t.value} pt="md">
            {t.element}
          </Tabs.Panel>
        ))}
      </Tabs>
    </Stack>
  );
}
