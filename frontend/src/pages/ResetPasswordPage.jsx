import { Alert, Anchor, Button, Loader, PasswordInput, Stack, Text, Title } from '@mantine/core';
import { IconAlertCircle, IconCircleCheck } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { auth as authApi } from '../api';
import { useAuth } from '../auth/AuthProvider';
import { AuthLayout } from '../components/AuthLayout';
import { newPasswordProblem, resetError, tokenFromHash } from '../lib/recovery';

function ErrorNote({ children }) {
  if (!children) return null;
  return (
    <Alert role="alert" color="red" variant="light" radius="md" icon={<IconAlertCircle size={18} stroke={1.8} />}>
      {children}
    </Alert>
  );
}

/**
 * Choose a new password with a reset link (an e-mailed one, or one HR handed over). The token is in the address's
 * fragment, which no server sees; the page reads it once, takes it out of the address bar and the history, checks it,
 * and sends it with the new password. No one is signed in here: afterwards the person signs in as usual, with their
 * two-step code if they use one (docs/security/remediation/account-recovery.md).
 */
export default function ResetPasswordPage() {
  const loc = useLocation();
  const nav = useNavigate();
  const { refresh } = useAuth();
  const [token] = useState(() => tokenFromHash(loc.hash));
  const [stage, setStage] = useState(token ? 'checking' : 'invalid'); // checking | ready | invalid | done
  const [email, setEmail] = useState('');
  const [next, setNext] = useState('');
  const [again, setAgain] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (loc.hash) nav(loc.pathname, { replace: true });
  }, [loc.hash, loc.pathname, nav]);

  useEffect(() => {
    if (!token) return undefined;
    let live = true;
    authApi
      .checkResetLink(token)
      .then((r) => {
        if (!live) return;
        setEmail(r.email);
        setStage('ready');
      })
      .catch((e) => {
        if (!live) return;
        const m = resetError(e);
        setError(m.message);
        setStage(m.restart ? 'invalid' : 'ready');
      });
    return () => {
      live = false;
    };
  }, [token]);

  const submit = async (e) => {
    e.preventDefault();
    const problem = newPasswordProblem(next, again);
    if (problem) {
      setError(problem);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await authApi.resetPassword(token, next);
      setStage('done');
      await refresh();
    } catch (err) {
      const m = resetError(err);
      setError(m.message);
      if (m.restart) setStage('invalid');
    } finally {
      setBusy(false);
    }
  };

  const back = (
    <Anchor component={Link} to="/login" size="sm" c="dimmed">
      Back to sign in
    </Anchor>
  );

  if (stage === 'checking') {
    return (
      <AuthLayout title="Choose a new password" below={back}>
        <Stack align="center" py="xl">
          <Loader size="sm" aria-label="Checking the link" />
        </Stack>
      </AuthLayout>
    );
  }

  if (stage === 'invalid') {
    return (
      <AuthLayout title="Link no longer works" below={back}>
        <Stack gap="md">
          <Title order={1} fz={24}>
            This link no longer works
          </Title>
          <Text size="sm" c="dimmed">
            {error ?? 'The link is incomplete. Open it again from your email, or copy the whole address into the browser.'}
          </Text>
          <Text size="sm" c="dimmed">
            Ask for a new link, or ask your HR team to reset your password.
          </Text>
          <Button component={Link} to="/forgot-password" variant="default" size="md" fullWidth>
            Ask for a new link
          </Button>
        </Stack>
      </AuthLayout>
    );
  }

  if (stage === 'done') {
    return (
      <AuthLayout title="Password changed">
        <Stack gap="md">
          <IconCircleCheck size={36} stroke={1.6} color="var(--mantine-color-teal-6)" aria-hidden />
          <Title order={1} fz={24}>
            Password changed
          </Title>
          <Text size="sm" c="dimmed">
            Every device signed in to your account has been signed out. Sign in with your new password; if you use two-step sign-in, you
            still need your code.
          </Text>
          <Button component={Link} to="/login" size="md" fullWidth>
            Sign in
          </Button>
        </Stack>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title="Choose a new password" below={back}>
      <Stack gap="lg" component="form" onSubmit={submit}>
        <div>
          <Title order={1} fz={24}>
            Choose a new password
          </Title>
          <Text size="sm" c="dimmed" mt={6}>
            {email ? (
              <>
                For the account <b style={{ overflowWrap: 'anywhere' }}>{email}</b>. You sign in with this email afterwards.
              </>
            ) : (
              'You sign in with your new password afterwards.'
            )}
          </Text>
        </div>
        <ErrorNote>{error}</ErrorNote>
        {/* Lets password managers save the new password under the right account. */}
        <input type="email" name="username" autoComplete="username" value={email} readOnly hidden />
        <PasswordInput
          label="New password"
          description="At least 12 characters. A short sentence is easy to remember and hard to guess."
          value={next}
          onChange={(e) => setNext(e.currentTarget.value)}
          required
          autoFocus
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
          Save new password
        </Button>
      </Stack>
    </AuthLayout>
  );
}
