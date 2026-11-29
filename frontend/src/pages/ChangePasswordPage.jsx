import { Alert, Anchor, Button } from '@mantine/core';
import { IconAlertCircle, IconKey, IconLock, IconLockCheck } from '@tabler/icons-react';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { auth as authApi } from '../api';
import { useAuth } from '../auth/AuthProvider';
import { AuthField, AuthHeading, AuthLayout } from '../components/AuthLayout';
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
      setError(err?.status === 0 ? 'Empora cannot be reached right now. Check your connection and try again.' : sentence(err?.message));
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
          <Anchor component="button" type="button" size="sm" onClick={signOut}>
            Sign out
          </Anchor>
        ) : (
          <Anchor component={Link} to="/me/profile/security" size="sm">
            Back to Sign-in security
          </Anchor>
        )
      }
    >
      <form className="hj-auth-form" onSubmit={submit}>
        <AuthHeading title={forced ? 'Choose a new password' : 'Change password'} icon={<IconLockCheck size={26} stroke={1.6} />}>
          {forced
            ? 'Your account needs a new password before you continue. You will then sign in again with it.'
            : 'You will be signed out everywhere and asked to sign in again.'}
        </AuthHeading>
        {error ? (
          <Alert role="alert" color="red" variant="light" icon={<IconAlertCircle size={18} stroke={1.8} />}>
            {error}
          </Alert>
        ) : null}
        <AuthField
          password
          icon={<IconKey size={18} stroke={1.7} aria-hidden />}
          label={forced ? 'Password you were given' : 'Current password'}
          value={cur}
          onChange={(e) => setCur(e.currentTarget.value)}
          required
          autoComplete="current-password"
          visibilityToggleButtonProps={{ 'aria-label': 'Show password' }}
          visibilityToggleFocusable
        />
        <AuthField
          password
          icon={<IconLock size={18} stroke={1.7} aria-hidden />}
          label="New password"
          description="At least 12 characters. A short sentence is easy to remember and hard to guess."
          value={next}
          onChange={(e) => setNext(e.currentTarget.value)}
          required
          autoComplete="new-password"
          visibilityToggleButtonProps={{ 'aria-label': 'Show new password' }}
          visibilityToggleFocusable
        />
        <AuthField
          password
          icon={<IconLock size={18} stroke={1.7} aria-hidden />}
          label="Repeat new password"
          value={again}
          onChange={(e) => setAgain(e.currentTarget.value)}
          required
          autoComplete="new-password"
          visibilityToggleButtonProps={{ 'aria-label': 'Show repeated password' }}
          visibilityToggleFocusable
        />
        <Button type="submit" loading={busy} className="hj-auth-submit" fullWidth>
          Change password
        </Button>
      </form>
    </AuthLayout>
  );
}
