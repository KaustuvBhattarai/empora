import { Button, Group, MultiSelect, NumberInput, SegmentedControl, Select, Stack, Text, TextInput, Title } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { workforce } from '../../api/workforce';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { Drawer } from '../../components/Panel';
import { CALCS, eligibilityText, paysText, typeBody, typeForm, typeValid, UNITS } from '../../lib/allowanceTypes';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

function TypeDrawer({ editing, onClose, onSaved, meta }) {
  const [f, setF] = useState(() => typeForm(editing?.id ? editing : null));
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const save = async () => {
    setBusy(true);
    try {
      if (editing?.id) await workforce.saveAllowanceType(editing.id, typeBody(f));
      else await workforce.createAllowanceType(typeBody(f));
      toast.ok('Allowance type saved.');
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened onClose={onClose} position="right" size="lg" title={editing?.id ? 'Edit allowance type' : 'Add an allowance type'}>
      <Stack gap="md">
        <Group grow align="flex-start">
          <TextInput label="Name" required value={f.name} onChange={(e) => set('name')(e.currentTarget.value)} maxLength={80} />
          <TextInput
            label="Code"
            description="Made from the name when left empty."
            value={f.code}
            onChange={(e) => set('code')(e.currentTarget.value.toUpperCase())}
            maxLength={30}
          />
        </Group>
        <Select
          label="Pay posting income head"
          description="An earning with no formula that is not pro-rated by paid days."
          required
          data={(meta.components ?? []).map((c) => ({ value: c.code, label: `${c.name} (${c.code})` }))}
          value={f.componentCode}
          onChange={set('componentCode')}
          searchable
          nothingFoundMessage="Add such an earning to the pay structure first"
        />
        <Title order={5}>Calculation</Title>
        <Group grow align="flex-end">
          <div>
            <Text size="sm" fw={500} mb={4}>
              Units
            </Text>
            <SegmentedControl fullWidth data={UNITS} value={f.unit} onChange={set('unit')} />
          </div>
          <div>
            <Text size="sm" fw={500} mb={4}>
              Pays
            </Text>
            <SegmentedControl fullWidth data={CALCS} value={f.calc} onChange={set('calc')} />
          </div>
        </Group>
        <Group grow align="flex-start">
          {f.calc === 'amount' ? (
            <NumberInput label="Amount per unit" required min={0.01} decimalScale={2} value={f.amount} onChange={set('amount')} />
          ) : (
            <NumberInput
              label="Rate of the day’s wage per unit"
              description="1 is a full day’s wage."
              required
              min={0.0001}
              max={10}
              decimalScale={4}
              value={f.rate}
              onChange={set('rate')}
            />
          )}
          <NumberInput label="Most units in one request" min={0.01} decimalScale={2} value={f.maxUnits} onChange={set('maxUnits')} />
        </Group>
        <Title order={5}>Eligibility</Title>
        <Text size="xs" c="dimmed">
          Leave a list empty for everyone.
        </Text>
        <MultiSelect
          label="Levels"
          data={meta.levels ?? []}
          value={f.eligibleLevels}
          onChange={set('eligibleLevels')}
          searchable
          clearable
        />
        <MultiSelect
          label="Positions"
          data={(meta.positions ?? []).map((p) => ({ value: p.id, label: p.name }))}
          value={f.eligibleDesignationIds}
          onChange={set('eligibleDesignationIds')}
          searchable
          clearable
        />
        <MultiSelect
          label="Worker categories"
          data={(meta.categories ?? []).map((c) => ({ value: c.id, label: c.name }))}
          value={f.eligibleCategoryIds}
          onChange={set('eligibleCategoryIds')}
          searchable
          clearable
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!typeValid(f)} onClick={save}>
            Save
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

/** Rigo's Allowance Types: the allowances employees may ask for, approved through the allowance request flow. */
export function AllowanceTypesSection() {
  const [archived, setArchived] = useState('active');
  const q = useQuery(() => workforce.allowanceTypes({ archived: archived === 'archived' }), [archived]);
  const [editing, setEditing] = useState(null);
  const [removing, setRemoving] = useState(null);
  const meta = q.data ?? {};
  const act = async (fn, ok) => {
    try {
      await fn();
      toast.ok(ok);
      q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack gap="sm">
      <Group justify="space-between" align="flex-end">
        <div>
          <Title order={4}>Allowance types</Title>
          <Text size="sm" c="dimmed">
            Allowances employees ask for, such as a site or field allowance. Approved requests are paid on the next payslip.
          </Text>
        </div>
        <Group gap="xs">
          <SegmentedControl
            size="xs"
            value={archived}
            onChange={setArchived}
            data={[
              { value: 'active', label: 'Active' },
              { value: 'archived', label: 'Archived' },
            ]}
          />
          <Button variant="default" leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setEditing({})}>
            Add a type
          </Button>
        </Group>
      </Group>
      <DataTable
        rows={meta.types ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={q.reload}
        emptyTitle={archived === 'archived' ? 'No archived allowance types' : 'No allowance types'}
        emptyHint="Until a type is added, nobody can ask for an allowance."
        columns={[
          {
            key: 'name',
            header: 'Allowance',
            render: (r) => (
              <>
                <Text size="sm" fw={500}>
                  {r.name}
                </Text>
                <Text size="xs" c="dimmed">
                  {r.code} · paid on {r.componentName ?? r.componentCode}
                </Text>
              </>
            ),
          },
          { key: 'pays', header: 'Calculation', render: (r) => paysText(r) },
          { key: 'who', header: 'Eligibility', render: (r) => eligibilityText(r, meta.positions, meta.categories) },
          { key: 'n', header: 'Requests', align: 'right', render: (r) => r.requests },
          {
            key: 'a',
            render: (r) => (
              <Group gap={4} justify="flex-end">
                {r.active ? (
                  <Button size="compact-xs" variant="subtle" onClick={() => setEditing(r)}>
                    Edit
                  </Button>
                ) : null}
                <Button
                  size="compact-xs"
                  variant="subtle"
                  onClick={() => act(() => workforce.archiveAllowanceType(r.id, r.active), r.active ? 'Archived.' : 'Restored.')}
                >
                  {r.active ? 'Archive' : 'Restore'}
                </Button>
                {r.requests === 0 ? (
                  <Button size="compact-xs" variant="subtle" color="red" onClick={() => setRemoving(r)}>
                    Delete
                  </Button>
                ) : null}
              </Group>
            ),
          },
        ]}
      />
      {editing ? (
        <TypeDrawer
          editing={editing}
          meta={meta}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            q.reload();
          }}
        />
      ) : null}
      <ConfirmDialog
        opened={!!removing}
        title="Delete the allowance type"
        message="Only a type no request uses can be deleted. One that was asked for is archived instead."
        confirmLabel="Delete"
        onClose={() => setRemoving(null)}
        onConfirm={async () => {
          const r = removing;
          setRemoving(null);
          await act(() => workforce.deleteAllowanceType(r.id), 'Deleted.');
        }}
      />
    </Stack>
  );
}
