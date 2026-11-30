import {
  Anchor,
  Button,
  Checkbox,
  Group,
  MultiSelect,
  Paper,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconPlus, IconShieldLock } from '@tabler/icons-react';
import { useState } from 'react';
import { roles as rolesApi } from '../../api/admin';
import { EmptyState } from '../../components/EmptyState';
import { SectionTitle } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { ROLE_HELP, ROLE_LABEL } from '../../lib/access';
import { ROLE_STEPS, grantsLabel, holderOptions, rightsLabel, rightsOf, roleBody, roleReady, toggleRight } from '../../lib/customRoles';
import { plural } from '../../lib/format';
import { toast } from '../../lib/toast';

/** The rights of one step as checkboxes, each with what it covers and the Rigo rights it stands for. */
function RightsChecklist({ catalogue, group, value, onChange }) {
  return (
    <Stack gap="sm">
      {rightsOf(catalogue, group).map((r) => (
        <Checkbox
          key={r.key}
          checked={value.includes(r.key)}
          onChange={(e) => onChange(toggleRight(catalogue, value, r.key, e.currentTarget.checked))}
          label={r.label}
          description={r.rigo.length ? `${r.help} In Rigo: ${r.rigo.join(', ')}.` : r.help}
        />
      ))}
    </Stack>
  );
}

/** One custom role as a solid card: its rights, what they give, and the people who hold it. */
function RoleCard({ role, catalogue, users, isAdmin, onEdit, reload }) {
  const [adding, setAdding] = useState([]);
  const [busy, setBusy] = useState(false);
  const act = async (fn, done) => {
    setBusy(true);
    try {
      await fn();
      if (done) toast.ok(done);
      await reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const active = role.status === 'active';
  return (
    <Paper withBorder p="md" radius="md">
      <Stack gap="sm">
        <Group justify="space-between" align="flex-start" wrap="nowrap">
          <div style={{ minWidth: 0 }}>
            <Text fw={600} style={{ overflowWrap: 'anywhere' }}>
              {role.name}
            </Text>
            {role.description ? (
              <Text size="sm" c="dimmed">
                {role.description}
              </Text>
            ) : null}
          </div>
          <StatusPill tone={active ? 'success' : 'neutral'}>{active ? 'Active' : 'Disabled'}</StatusPill>
        </Group>
        <div>
          <Text size="xs" c="dimmed">
            Rights
          </Text>
          <Text size="sm">{rightsLabel(catalogue, role.rights) || '—'}</Text>
          <Text size="xs" c="dimmed" mt={4}>
            The same access as {grantsLabel(catalogue, role.rights) || 'no built-in role'}.
          </Text>
        </div>
        <div>
          <Text size="xs" c="dimmed">
            {plural(role.holders.length, 'person', 'people')}
          </Text>
          {role.holders.length ? (
            <Stack gap={2} mt={2}>
              {role.holders.map((h) => (
                <Group key={h.id} gap="xs" justify="space-between" wrap="nowrap">
                  <Text size="sm" style={{ overflowWrap: 'anywhere' }} c={h.status === 'active' ? undefined : 'dimmed'}>
                    {h.name}
                  </Text>
                  {isAdmin ? (
                    <Anchor
                      component="button"
                      size="xs"
                      c="red"
                      disabled={busy}
                      onClick={() => act(() => rolesApi.unassign(role.id, [h.id]), `${h.name} no longer holds ${role.name}.`)}
                    >
                      Remove
                    </Anchor>
                  ) : null}
                </Group>
              ))}
            </Stack>
          ) : null}
        </div>
        {isAdmin && active ? (
          <Group gap="xs" align="flex-end" wrap="nowrap">
            <MultiSelect
              size="xs"
              style={{ flex: 1 }}
              placeholder="Add people"
              aria-label={`Add people to ${role.name}`}
              searchable
              data={holderOptions(users, role)}
              value={adding}
              onChange={setAdding}
              nothingFoundMessage="No one else to add"
            />
            <Button
              size="xs"
              disabled={!adding.length}
              loading={busy}
              onClick={() =>
                act(async () => {
                  await rolesApi.assign(role.id, adding);
                  setAdding([]);
                }, 'Added. It applies from their next click.')
              }
            >
              Add
            </Button>
          </Group>
        ) : null}
        {isAdmin ? (
          <Group gap="xs" justify="flex-end">
            <Button size="xs" variant="subtle" onClick={() => onEdit(role)}>
              Edit
            </Button>
            <Button
              size="xs"
              variant="subtle"
              color={active ? 'red' : 'gray'}
              disabled={busy}
              onClick={() =>
                act(
                  () => rolesApi.update(role.id, { status: active ? 'disabled' : 'active' }),
                  active ? `${role.name} disabled; its holders lose its rights.` : `${role.name} is active again.`,
                )
              }
            >
              {active ? 'Disable' : 'Enable'}
            </Button>
          </Group>
        ) : null}
      </Stack>
    </Paper>
  );
}

/**
 * Users & roles › Roles (AD-10, Rigo's RigoHR Roles): the built-in roles, and the company's own roles made of Empora's
 * rights in two steps, Module rights and Administrative rights. Only an administrator changes them; the server checks
 * every change (no right gives more than its built-in role, the last administrator stays).
 */
export function RolesPanel({ q, users, isAdmin }) {
  const [edit, setEdit] = useState(null);
  const [step, setStep] = useState('module');
  const [busy, setBusy] = useState(false);
  const catalogue = q.data;
  const roles = q.data?.roles ?? [];
  const open = (role) => {
    setStep('module');
    setEdit(
      role
        ? { id: role.id, name: role.name, description: role.description ?? '', rights: role.rights, was: role.rights }
        : { name: '', description: '', rights: [] },
    );
  };
  const save = async () => {
    setBusy(true);
    try {
      if (edit.id) {
        await rolesApi.update(edit.id, roleBody(edit));
        if (edit.rights.join() !== edit.was.join()) await rolesApi.setRights(edit.id, edit.rights);
      } else await rolesApi.create(roleBody(edit));
      toast.ok(`${edit.name.trim()} saved. Its holders get the change at their next click.`);
      setEdit(null);
      await q.reload();
    } catch (e) {
      toast.err(e, 'Not saved');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack gap="xl">
      <div>
        <SectionTitle hint="Empora's own roles. Give them on the Users tab.">Built-in roles</SectionTitle>
        <Paper withBorder p="md" radius="md">
          <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="md">
            {(catalogue?.builtIn ?? Object.keys(ROLE_LABEL)).map((r) => (
              <div key={r}>
                <Text size="sm" fw={500}>
                  {ROLE_LABEL[r] ?? r}
                </Text>
                <Text size="xs" c="dimmed">
                  {ROLE_HELP[r]}
                </Text>
              </div>
            ))}
          </SimpleGrid>
        </Paper>
      </div>
      <div>
        <SectionTitle
          hint="Your own roles, made of Empora's rights. A role never gives more than the built-in roles its rights stand for."
          actions={
            isAdmin ? (
              <Button size="xs" leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => open()}>
                New role
              </Button>
            ) : null
          }
        >
          Custom roles
        </SectionTitle>
        {q.error ? (
          <Text size="sm" c="red">
            {String(q.error.message ?? q.error)}
          </Text>
        ) : roles.length ? (
          <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
            {roles.map((r) => (
              <RoleCard key={r.id} role={r} catalogue={catalogue} users={users} isAdmin={isAdmin} onEdit={open} reload={q.reload} />
            ))}
          </SimpleGrid>
        ) : q.loading ? null : (
          <EmptyState
            icon={<IconShieldLock size={20} stroke={1.6} />}
            title="No custom roles yet"
            hint="Make a role such as HR officer or Payroll desk from the rights people need, then add people to it."
            {...(isAdmin ? { action: { label: 'New role', onClick: () => open() } } : {})}
          />
        )}
      </div>
      <Drawer opened={!!edit} onClose={() => setEdit(null)} size="md" title={edit?.id ? 'Edit role' : 'New role'}>
        {edit ? (
          <Stack gap="md">
            <TextInput
              label="Name"
              required
              maxLength={80}
              value={edit.name}
              onChange={(e) => {
                const v = e.currentTarget.value;
                setEdit((x) => ({ ...x, name: v }));
              }}
            />
            <Textarea
              label="Description"
              autosize
              minRows={2}
              maxLength={500}
              value={edit.description}
              onChange={(e) => {
                const v = e.currentTarget.value;
                setEdit((x) => ({ ...x, description: v }));
              }}
            />
            <SegmentedControl fullWidth value={step} onChange={setStep} data={ROLE_STEPS} aria-label="Which rights" />
            <RightsChecklist
              catalogue={catalogue}
              group={step}
              value={edit.rights}
              onChange={(rights) => setEdit((x) => ({ ...x, rights }))}
            />
            <Text size="xs" c="dimmed">
              {edit.rights.length ? `The same access as ${grantsLabel(catalogue, edit.rights)}.` : 'Pick at least one right.'}
            </Text>
            <Group justify="flex-end" gap="xs">
              <Button variant="default" onClick={() => setEdit(null)}>
                Cancel
              </Button>
              {step === 'module' ? (
                <Button variant="default" onClick={() => setStep('admin')}>
                  Next
                </Button>
              ) : null}
              <Button loading={busy} disabled={!roleReady(edit)} onClick={save}>
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
    </Stack>
  );
}
