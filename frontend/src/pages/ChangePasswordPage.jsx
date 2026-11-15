import { Alert, Anchor, Button, PasswordInput, Stack, Text, Title } from '@mantine/core';
import { IconAlertCircle } from '@tabler/icons-react';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { auth as authApi } from '../api';
import { useAuth } from '../auth/AuthProvider';
import { AuthLayout } from '../components/AuthLayout';
import { sentence } from '../lib/errors';
import { toast } from '../lib/toast';

/**
 * Change the password: required after an administrator set one (first sign-in), or chosen from Sign-in security.
 * A person who must change it can still sign out instead (audit 03 AUTH-2).
 */
export default function ChangePasswordPage() {
  const { user, refresh, logout } = useAuth();
  const nav = useNavigate();
  const [cur, setCur] = useState('');
  const [next, setNext] = useState('');
  const [again, setAgain] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const forced = !!user?.mustChangePassword;
  const submit = async (e) => {
    e.preventDefault();
    if (next !== again) {
      setError('The two new passwords do not match. Type the same password in both fields.');
      return;
    }
    if (next.length < 12) {
      setError('Use at least 12 characters. A short sentence works well.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await authApi.changePassword(cur, next);
      toast.ok('Password changed. Please sign in again.');
      await refresh();
      nav('/login', { replace: true });
    } catch (err) {
      setError(err?.status === 0 ? 'Hajiri cannot be reached right now. Check your connection and try again.' : sentence(err?.message));
    } finally {
      setBusy(false);
    }
  };
  const signOut = async () => {
    await logout();
    nav('/login', { replace: true });
  };
  return (
    <AuthLayout
      title={forced ? 'Choose a new password' : 'Change password'}
      below={
        forced ? (
          <Anchor component="button" type="button" size="sm" c="dimmed" onClick={signOut}>
            Sign out
          </Anchor>
        ) : (
          <Anchor component={Link} to="/me/profile/security" size="sm" c="dimmed">
            Back to Sign-in security
          </Anchor>
        )
      }
    >
      <Stack gap="lg" component="form" onSubmit={submit}>
        <div>
          <Title order={1} fz={24}>
            {forced ? 'Choose a new password' : 'Change password'}
          </Title>
          <Text size="sm" c="dimmed" mt={6}>
            {forced
              ? 'Your account needs a new password before you continue. You will then sign in again with it.'
              : 'You will be signed out everywhere and asked to sign in again.'}
          </Text>
        </div>
        {error ? (
          <Alert role="alert" color="red" variant="light" radius="md" icon={<IconAlertCircle size={18} stroke={1.8} />}>
            {error}
          </Alert>
        ) : null}
        <PasswordInput
          label={forced ? 'Password you were given' : 'Current password'}
          value={cur}
          onChange={(e) => setCur(e.currentTarget.value)}
          required
          autoComplete="current-password"
          size="md"
          visibilityToggleButtonProps={{ 'aria-label': 'Show password' }}
          visibilityToggleFocusable
        />
        <PasswordInput
          label="New password"
          description="At least 12 characters. A short sentence is easy to remember and hard to guess."
          value={next}
          onChange={(e) => setNext(e.currentTarget.value)}
          required
          autoComplete="new-password"
          size="md"
          visibilityToggleButtonProps={{ 'aria-label': 'Show new password' }}
          visibilityToggleFocusable
        />
        <PasswordInput
          label="Repeat new password"
          value={again}
          onChange={(e) => setAgain(e.currentTarget.value)}
          required
          autoComplete="new-password"
          size="md"
          visibilityToggleButtonProps={{ 'aria-label': 'Show repeated password' }}
          visibilityToggleFocusable
        />
        <Button type="submit" loading={busy} size="md" fullWidth>
          Change password
        </Button>
      </Stack>
    </AuthLayout>
  );
}
