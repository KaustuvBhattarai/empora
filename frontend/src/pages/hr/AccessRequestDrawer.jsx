import { Button, Group, SegmentedControl, Select, Stack, Text, Textarea } from '@mantine/core';
import { useState } from 'react';
import { Drawer } from '@/components/Panel';
import { access as accessApi } from '../../api/access';
import { EmployeePicker } from '../../components/EmployeePicker';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

/** Ask a system's owner to give or remove access (EV-28): one system and role, or every role of an access group.
 *  `employeeId` fixes the person (the employee record); `systems` is the access.systems() data; `holds` what they hold. */
export function AccessRequestDrawer({ opened, onClose, employeeId, systems, holds = [], initial, onDone }) {
  const blank = { employeeId: employeeId ?? null, action: 'grant', by: 'system', systemId: null, roleId: null, groupId: null, reason: '' };
  const [form, setForm] = useState({ ...blank, ...(initial ?? {}) });
  const [busy, setBusy] = useState(false);
  const all = systems?.systems ?? [];
  const system = all.find((s) => s.id === form.systemId);
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  // On the register page the person is chosen here, so what they hold is read once they are.
  const picked = useQuery(
    () => (!employeeId && form.employeeId && form.action === 'revoke' ? accessApi.employee(form.employeeId) : Promise.resolve(null)),
    [employeeId, form.employeeId, form.action],
  );
  const held = employeeId ? holds : (picked.data?.holds ?? []);
  const close = () => {
    setForm({ ...blank, ...(initial ?? {}) });
    onClose();
  };
  const revokeOptions = held.map((h) => ({
    value: `${h.system_id}|${h.role_id ?? ''}`,
    label: h.role_name ? `${h.system_name} as ${h.role_name}` : h.system_name,
  }));
  const submit = async () => {
    setBusy(true);
    try {
      const body = { employeeId: form.employeeId, action: form.action, reason: form.reason.trim() || null };
      if (form.action === 'grant' && form.by === 'group') body.groupId = form.groupId;
      else Object.assign(body, { systemId: form.systemId, roleId: form.roleId || null });
      const r = await accessApi.request(body);
      toast.ok(
        `${r.ids.length === 1 ? 'Sent to the system owner' : `${r.ids.length} changes sent to the system owners`}.${
          r.skipped?.length ? ` Skipped ${r.skipped.join('; ')}.` : ''
        }`,
      );
      close();
      onDone?.();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const ready =
    form.employeeId &&
    (form.action === 'grant' && form.by === 'group' ? form.groupId : form.systemId && (!system?.roles.length || form.roleId));
  return (
    <Drawer opened={opened} onClose={close} position="right" size="md" title={<Text fw={600}>Ask for an access change</Text>}>
      <Stack gap="md">
        {employeeId ? null : <EmployeePicker required value={form.employeeId} onChange={(v) => set({ employeeId: v })} />}
        <SegmentedControl
          value={form.action}
          onChange={(v) => set({ action: v, systemId: null, roleId: null, groupId: null, by: 'system' })}
          data={[
            { value: 'grant', label: 'Give access' },
            { value: 'revoke', label: 'Remove access' },
          ]}
        />
        {form.action === 'grant' ? (
          <>
            {(systems?.groups ?? []).length ? (
              <SegmentedControl
                size="xs"
                value={form.by}
                onChange={(v) => set({ by: v, systemId: null, roleId: null, groupId: null })}
                data={[
                  { value: 'system', label: 'A system' },
                  { value: 'group', label: 'An access group' },
                ]}
              />
            ) : null}
            {form.by === 'group' ? (
              <Select
                label="Access group"
                required
                value={form.groupId}
                onChange={(v) => set({ groupId: v })}
                data={(systems?.groups ?? []).map((g) => ({ value: g.id, label: g.name }))}
              />
            ) : (
              <>
                <Select
                  label="System"
                  required
                  searchable
                  value={form.systemId}
                  onChange={(v) => set({ systemId: v, roleId: null })}
                  data={all.filter((s) => s.active).map((s) => ({ value: s.id, label: s.name }))}
                />
                {system?.roles.length ? (
                  <Select
                    label="Role"
                    required
                    value={form.roleId}
                    onChange={(v) => set({ roleId: v })}
                    data={system.roles.map((r) => ({ value: r.id, label: r.name }))}
                  />
                ) : null}
              </>
            )}
          </>
        ) : (
          <Select
            label="Access to remove"
            required
            placeholder={revokeOptions.length ? 'Choose' : 'They hold no access'}
            value={form.systemId ? `${form.systemId}|${form.roleId ?? ''}` : null}
            onChange={(v) => {
              const [s, r] = (v ?? '|').split('|');
              set({ systemId: s || null, roleId: r || null });
            }}
            data={revokeOptions}
          />
        )}
        <Textarea
          label="Reason (optional)"
          autosize
          minRows={2}
          maxLength={1000}
          value={form.reason}
          onChange={(e) => set({ reason: e.currentTarget.value })}
        />
        <Text size="xs" c="dimmed">
          The system&apos;s owner approves it in Approvals; HR does when the system has no owner.
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={close}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!ready} onClick={submit}>
            Send
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}
