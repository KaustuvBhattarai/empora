import {
  Button,
  Card,
  Group,
  MultiSelect,
  NumberInput,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { ot as otApi } from '../../api';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { Drawer } from '../../components/Panel';
import {
  AUTO_KINDS,
  autoRulesBody,
  autoRulesForm,
  codeFromName,
  constraintText,
  eligibilityText,
  rateText,
  typeBody,
  typeForm,
  typeValid,
} from '../../lib/otTypes';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

function Section({ title, children }) {
  return (
    <Stack gap="xs">
      <Title order={5}>{title}</Title>
      {children}
    </Stack>
  );
}

const minutesInput = (label, value, onChange, description) => (
  <NumberInput
    label={label}
    description={description}
    suffix=" min"
    min={0}
    max={1440}
    allowDecimal={false}
    value={value}
    onChange={onChange}
  />
);

/** Add or change one type: Rigo's Overtime name, Pay posting income head, Calculation, Constraints and Eligibility. */
function TypeForm({ type, choices, onDone, onCancel }) {
  const [v, setV] = useState(typeForm(null));
  const [busy, setBusy] = useState(false);
  useEffect(() => setV(typeForm(type)), [type]);
  const set = (k) => (x) => setV((cur) => ({ ...cur, [k]: x }));
  const save = async () => {
    setBusy(true);
    try {
      if (type?.id) await otApi.saveType(type.id, typeBody(v));
      else await otApi.addType(typeBody(v));
      toast.ok(type?.id ? 'Overtime type saved.' : 'Overtime type added.');
      onDone();
    } catch (e) {
      toast.err(e, 'Not saved');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card withBorder padding="md">
      <Stack gap="lg">
        <Stack gap="sm">
          <TextInput label="Overtime name" required value={v.name} onChange={(e) => set('name')(e.currentTarget.value)} data-autofocus />
          <Group grow align="flex-start">
            <TextInput
              label="Code"
              placeholder={codeFromName(v.name) || 'FESTIVAL_OVERTIME'}
              description="Capital letters, digits and _."
              value={v.code}
              onChange={(e) => set('code')(e.currentTarget.value.toUpperCase())}
            />
            <Select
              label="Pay posting income head"
              description="The earning the overtime of this type is paid on."
              required
              searchable
              data={choices.components.map((c) => ({ value: c.code, label: `${c.name} (${c.code})` }))}
              value={v.componentCode}
              onChange={set('componentCode')}
              nothingFoundMessage="Only OT or an earning with no formula that is not pro-rated"
            />
          </Group>
        </Stack>
        <Section title="Calculation">
          <SegmentedControl
            value={v.rateMethod}
            onChange={set('rateMethod')}
            data={[
              { value: 'multiplier', label: 'Percentage' },
              { value: 'fixed', label: 'Fixed rate per hour' },
            ]}
            aria-label="Calculation"
          />
          {v.rateMethod === 'fixed' ? (
            <NumberInput
              label="Rate per hour"
              prefix="Rs "
              min={0.01}
              decimalScale={2}
              thousandSeparator=","
              value={v.fixedRate}
              onChange={set('fixedRate')}
            />
          ) : (
            <NumberInput
              label="Percentage of the hourly wage"
              description="At least 150% (Labour Act Sec 31(1))."
              suffix="%"
              min={150}
              max={500}
              step={25}
              allowDecimal={false}
              value={v.percent}
              onChange={set('percent')}
            />
          )}
        </Section>
        <Section title="Constraints">
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            {minutesInput('Minimum a day', v.minDayMin, set('minDayMin'), 'Empty: no minimum.')}
            {minutesInput('Maximum a day', v.maxDayMin, set('maxDayMin'), 'Empty: the company caps only.')}
            {minutesInput('Not counted before office start', v.excludeBeforeMin, set('excludeBeforeMin'))}
            {minutesInput('Not counted after office end', v.excludeAfterMin, set('excludeAfterMin'))}
          </SimpleGrid>
          <Switch label="Allowed on leave days" checked={v.allowOnLeave} onChange={(e) => set('allowOnLeave')(e.currentTarget.checked)} />
        </Section>
        <Section title="Eligibility">
          <Text size="xs" c="dimmed">
            Leave a list empty for everyone.
          </Text>
          <MultiSelect
            label="Levels"
            searchable
            clearable
            data={choices.levels}
            value={v.eligibleLevels}
            onChange={set('eligibleLevels')}
          />
          <MultiSelect
            label="Positions"
            searchable
            clearable
            data={choices.positions.map((p) => ({ value: p.id, label: p.name }))}
            value={v.eligibleDesignationIds}
            onChange={set('eligibleDesignationIds')}
          />
          <MultiSelect
            label="Worker categories"
            searchable
            clearable
            data={choices.categories.map((c) => ({ value: c.id, label: c.name }))}
            value={v.eligibleCategoryIds}
            onChange={set('eligibleCategoryIds')}
          />
        </Section>
        <Group justify="flex-end">
          <Button variant="default" onClick={onCancel}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!typeValid(v)} onClick={() => void save()}>
            {type?.id ? 'Save' : 'Add'}
          </Button>
        </Group>
      </Stack>
    </Card>
  );
}

/** Rigo's Automatic Overtime switch and rules: on a kind of day, overtime of a type after so many hours. */
function AutoRules({ opened, types }) {
  const q = useQuery(() => (opened ? otApi.autoRules() : Promise.resolve(null)), [opened]);
  const [on, setOn] = useState(false);
  const [form, setForm] = useState(autoRulesForm([]));
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!q.data) return;
    setOn(q.data.automaticOvertime);
    setForm(autoRulesForm(q.data.rules));
  }, [q.data]);
  const save = async () => {
    setBusy(true);
    try {
      await otApi.saveAutoRules(autoRulesBody(on, form));
      toast.ok('Automatic overtime rules saved.');
      await q.reload();
    } catch (e) {
      toast.err(e, 'Not saved');
    } finally {
      setBusy(false);
    }
  };
  const options = types.map((t) => ({ value: t.id, label: t.name }));
  return (
    <Card withBorder padding="md">
      <Stack gap="sm">
        <Group justify="space-between">
          <Title order={5}>Automatic overtime rules</Title>
          <Switch label="Automatic overtime" checked={on} onChange={(e) => setOn(e.currentTarget.checked)} />
        </Group>
        <Text size="xs" c="dimmed">
          While on, every minute worked after the hours below is overtime of the type, without a request; it is approved and paid as any
          overtime. Off, nothing below is used.
        </Text>
        {AUTO_KINDS.map((k) => (
          <Group key={k.value} grow align="flex-end">
            <Select
              label={k.label}
              placeholder="No rule"
              clearable
              data={options}
              value={form[k.value].otTypeId}
              onChange={(x) => setForm({ ...form, [k.value]: { ...form[k.value], otTypeId: x } })}
            />
            <NumberInput
              label="After"
              suffix=" h"
              min={0}
              max={24}
              step={0.5}
              decimalScale={2}
              disabled={!form[k.value].otTypeId}
              value={form[k.value].afterHours}
              onChange={(x) => setForm({ ...form, [k.value]: { ...form[k.value], afterHours: x } })}
            />
          </Group>
        ))}
        <Group justify="flex-end">
          <Button loading={busy} disabled={q.loading} onClick={() => void save()}>
            Save rules
          </Button>
        </Group>
      </Stack>
    </Card>
  );
}

/** Rigo's Overtime Types (Active and Archived) and Automatic Overtime Rules. HR only. */
export function OtTypesDrawer({ opened, onClose, onChanged }) {
  const [tab, setTab] = useState('active');
  const [editing, setEditing] = useState(null); // {} for a new type
  const [removing, setRemoving] = useState(null);
  const q = useQuery(() => (opened ? otApi.types(tab === 'archived' ? { archived: true } : {}) : Promise.resolve(null)), [opened, tab]);
  const types = q.data?.types ?? [];
  const choices = {
    components: q.data?.components ?? [],
    levels: q.data?.levels ?? [],
    positions: q.data?.positions ?? [],
    categories: q.data?.categories ?? [],
  };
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
    <Drawer opened={opened} onClose={onClose} size="xl" title="Overtime types">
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
        {editing ? <TypeForm type={editing} choices={choices} onDone={() => void changed()} onCancel={() => setEditing(null)} /> : null}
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
                    {[t.code, constraintText(t)].filter(Boolean).join(' · ')}
                  </Text>
                </>
              ),
            },
            { key: 'rate', header: 'Calculation', render: (t) => rateText(t) },
            { key: 'who', header: 'Eligibility', render: (t) => eligibilityText(t) },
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
        {tab === 'active' ? <AutoRules opened={opened} types={types} /> : null}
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
