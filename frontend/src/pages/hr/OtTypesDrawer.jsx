import { Button, Group, NumberInput, SegmentedControl, Select, Stack, Text, TextInput } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { ot as otApi } from '../../api';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { Drawer } from '../../components/Panel';
import { codeFromName } from '../../lib/otTypes';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const blank = { name: '', code: '', multiplier: 1.5, componentCode: null };

/** Add or change one type: Rigo's Overtime name, code, multiplier and Pay posting income head. */
function TypeForm({ type, components, onDone, onCancel }) {
  const [v, setV] = useState(blank);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setV(type?.id ? { name: type.name, code: type.code, multiplier: type.multiplier, componentCode: type.componentCode } : blank);
  }, [type]);
  const save = async () => {
    setBusy(true);
    try {
      const body = {
        name: v.name.trim(),
        code: v.code.trim() || codeFromName(v.name),
        multiplier: Number(v.multiplier),
        componentCode: v.componentCode,
      };
      if (type?.id) await otApi.saveType(type.id, body);
      else await otApi.addType(body);
      toast.ok(type?.id ? 'Overtime type saved.' : 'Overtime type added.');
      onDone();
    } catch (e) {
      toast.err(e, 'Not saved');
    } finally {
      setBusy(false);
    }
  };
  const valid = v.name.trim() && v.componentCode && Number(v.multiplier) >= 1.5 && Number(v.multiplier) <= 5;
  return (
    <Stack gap="sm">
      <TextInput
        label="Overtime name"
        required
        value={v.name}
        onChange={(e) => setV({ ...v, name: e.currentTarget.value })}
        data-autofocus
      />
      <Group grow align="flex-start">
        <TextInput
          label="Code"
          placeholder={codeFromName(v.name) || 'FESTIVAL_OVERTIME'}
          description="Capital letters, digits and _."
          value={v.code}
          onChange={(e) => setV({ ...v, code: e.currentTarget.value.toUpperCase() })}
        />
        <NumberInput
          label="Multiplier"
          description="Times the hourly wage; at least 1.5 (Labour Act Sec 31(1))."
          prefix="× "
          min={1.5}
          max={5}
          step={0.25}
          decimalScale={2}
          value={v.multiplier}
          onChange={(x) => setV({ ...v, multiplier: x })}
        />
      </Group>
      <Select
        label="Pay posting income head"
        description="The earning the overtime of this type is paid on."
        required
        searchable
        data={components.map((c) => ({ value: c.code, label: `${c.name} (${c.code})` }))}
        value={v.componentCode}
        onChange={(x) => setV({ ...v, componentCode: x })}
        nothingFoundMessage="Only OT or an earning with no formula that is not pro-rated"
      />
      <Group justify="flex-end">
        <Button variant="default" onClick={onCancel}>
          Cancel
        </Button>
        <Button loading={busy} disabled={!valid} onClick={() => void save()}>
          {type?.id ? 'Save' : 'Add'}
        </Button>
      </Group>
    </Stack>
  );
}

/** Rigo's Overtime Types (Active and Archived): what each type pays and where it posts. HR only. */
export function OtTypesDrawer({ opened, onClose, onChanged }) {
  const [tab, setTab] = useState('active');
  const [editing, setEditing] = useState(null); // {} for a new type
  const [removing, setRemoving] = useState(null);
  const q = useQuery(() => (opened ? otApi.types(tab === 'archived' ? { archived: true } : {}) : Promise.resolve(null)), [opened, tab]);
  const types = q.data?.types ?? [];
  const components = q.data?.components ?? [];
  const changed = async () => {
    setEditing(null);
    await q.reload();
    onChanged?.();
  };
  const archive = async (t, archived) => {
    try {
      await otApi.archiveType(t.id, archived);
      toast.ok(archived ? `${t.name} archived.` : `${t.name} is active again.`);
      await changed();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Drawer opened={opened} onClose={onClose} size="lg" title="Overtime types">
      <Stack gap="md">
        <Group justify="space-between">
          <SegmentedControl
            value={tab}
            onChange={setTab}
            data={[
              { value: 'active', label: 'Active' },
              { value: 'archived', label: 'Archived' },
            ]}
            aria-label="Types"
          />
          {tab === 'active' && !editing ? (
            <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setEditing({})}>
              Add overtime type
            </Button>
          ) : null}
        </Group>
        {editing ? (
          <TypeForm type={editing} components={components} onDone={() => void changed()} onCancel={() => setEditing(null)} />
        ) : null}
        <DataTable
          rows={types}
          rowKey={(t) => t.id}
          loading={q.loading}
          error={q.error}
          onRetry={q.reload}
          emptyTitle={tab === 'active' ? 'No overtime types yet' : 'Nothing archived'}
          emptyHint={tab === 'active' ? 'Overtime with no type is paid on OT at the day-type multipliers, as before.' : ''}
          columns={[
            {
              key: 'name',
              header: 'Overtime name',
              render: (t) => (
                <>
                  <Text size="sm" fw={500}>
                    {t.name}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {t.code}
                  </Text>
                </>
              ),
            },
            { key: 'multiplier', header: 'Multiplier', align: 'right', render: (t) => <span className="num">× {t.multiplier}</span> },
            { key: 'component', header: 'Pay posting income head', render: (t) => t.componentName ?? t.componentCode },
            { key: 'requests', header: 'Requests', align: 'right', render: (t) => <span className="num">{t.requests}</span> },
            {
              key: 'a',
              header: '',
              align: 'right',
              render: (t) => (
                <Group gap={4} justify="flex-end" wrap="nowrap">
                  {tab === 'active' ? (
                    <>
                      <Button size="xs" variant="subtle" onClick={() => setEditing(t)}>
                        Edit
                      </Button>
                      <Button size="xs" variant="subtle" color="gray" onClick={() => void archive(t, true)}>
                        Archive
                      </Button>
                    </>
                  ) : (
                    <Button size="xs" variant="subtle" onClick={() => void archive(t, false)}>
                      Restore
                    </Button>
                  )}
                  {!t.requests ? (
                    <Button size="xs" variant="subtle" color="red" onClick={() => setRemoving(t)}>
                      Delete
                    </Button>
                  ) : null}
                </Group>
              ),
            },
          ]}
        />
      </Stack>
      <ConfirmDialog
        opened={!!removing}
        title="Delete overtime type"
        confirmLabel="Delete"
        message={`${removing?.name ?? ''} is not used by any request and will be deleted.`}
        onConfirm={async () => {
          try {
            await otApi.deleteType(removing.id);
            toast.ok('Overtime type deleted.');
            setRemoving(null);
            await changed();
          } catch (e) {
            toast.err(e);
          }
        }}
        onClose={() => setRemoving(null)}
      />
    </Drawer>
  );
}
