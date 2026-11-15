import { Alert, Button, Checkbox, Group, Paper, Stack, Text, TextInput } from '@mantine/core';
import { useEffect, useState } from 'react';
import { settings as settingsApi } from '../api';
import { useAuth } from '../auth/AuthProvider';
import { toast } from '../lib/toast';

const ROLES = [
  { value: 'admin', label: 'Administrators', hint: 'Can add users and change roles.' },
  { value: 'hr', label: 'HR', hint: 'See salaries, bank details and every record.' },
  { value: 'manager', label: 'Managers', hint: 'Approve leave and attendance for their team.' },
  { value: 'employee', label: 'Everyone else', hint: 'Their own attendance, leave and payslips.' },
];

/**
 * Settings → Security: roles that must use two-step sign-in. Only an administrator changes it (it supervises HR), and
 * dropping a role needs a reason that is recorded and sent to the other administrators.
 */
export function SecurityPolicySettings({ value, onSaved }) {
  const { user, refresh, hasRole } = useAuth();
  const isAdmin = hasRole('admin');
  const saved = Array.isArray(value.require2faRoles) ? value.require2faRoles : [];
  const [roles, setRoles] = useState(saved);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setRoles(Array.isArray(value.require2faRoles) ? value.require2faRoles : []);
    setReason('');
  }, [value]);
  const affectsMe = !user?.twoFactorEnabled && (user?.roles ?? []).some((r) => roles.includes(r));
  const dropping = saved.filter((r) => !roles.includes(r));
  return (
    <Stack gap="lg">
      <Paper withBorder p="lg">
        <Text fw={600}>Two-step sign-in</Text>
        <Text size="sm" c="dimmed" mt={4} mb="md">
          People in the roles you tick must use a code from an authenticator app after their password. Anyone not set up yet is asked to do
          it at their next sign-in before they can use Hajiri.
        </Text>
        <Checkbox.Group value={roles} onChange={setRoles}>
          <Stack gap="sm">
            {ROLES.map((r) => (
              <Checkbox key={r.value} value={r.value} label={r.label} description={r.hint} disabled={!isAdmin} />
            ))}
          </Stack>
        </Checkbox.Group>
        {!isAdmin ? (
          <Text size="sm" c="dimmed" mt="md">
            Only an administrator can change who must use two-step sign-in.
          </Text>
        ) : null}
        {dropping.length ? (
          <TextInput
            mt="md"
            label="Why stop requiring two-step sign-in for these roles?"
            description="Required. The reason is recorded in the audit log and sent to the other administrators."
            value={reason}
            onChange={(e) => setReason(e.currentTarget.value)}
          />
        ) : null}
        {affectsMe ? (
          <Alert mt="md" color="orange" variant="light">
            This includes you. After saving you will be asked to set up two-step sign-in before continuing.
          </Alert>
        ) : null}
      </Paper>
      <Group justify="flex-end">
        <Button
          loading={busy}
          disabled={!isAdmin || (dropping.length > 0 && reason.trim().length < 10)}
          onClick={async () => {
            setBusy(true);
            try {
              await settingsApi.put('security.policy', {
                require2faRoles: roles,
                ...(dropping.length ? { reason: reason.trim() } : {}),
              });
              toast.ok('Security settings saved.');
              onSaved();
              await refresh();
            } catch (e) {
              toast.err(e);
            } finally {
              setBusy(false);
            }
          }}
        >
          Save changes
        </Button>
      </Group>
    </Stack>
  );
}
