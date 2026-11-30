import { Alert, Anchor, Button, Loader, Stack, Text } from '@mantine/core';
import { IconAlertCircle, IconCircleCheck, IconLinkOff, IconLock, IconLockCheck } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { auth as authApi } from '../api';
import { useAuth } from '../auth/AuthProvider';
import { AuthField, AuthHeading, AuthLayout } from '../components/AuthLayout';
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
  // An invitation's link (AD-7): the first password of a new account.
  const [invitation, setInvitation] = useState(false);
  const heading = invitation ? 'Choose your password' : 'Choose a new password';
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
        setInvitation(!!r.invitation);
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
    <Anchor component={Link} to="/login" size="sm">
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
        <div className="hj-auth-form">
          <AuthHeading title="This link no longer works" icon={<IconLinkOff size={26} stroke={1.6} />}>
            {error ?? 'The link is incomplete. Open it again from your email, or copy the whole address into the browser.'}
          </AuthHeading>
          <Text size="sm" className="hj-auth-note" ta="center">
            Ask for a new link, or ask your HR team to reset your password.
          </Text>
          <Button component={Link} to="/forgot-password" className="hj-auth-submit" fullWidth>
            Ask for a new link
          </Button>
        </div>
      </AuthLayout>
    );
  }

  if (stage === 'done') {
    return (
      <AuthLayout title="Password changed">
        <div className="hj-auth-form">
          <AuthHeading title="Password changed" icon={<IconCircleCheck size={28} stroke={1.6} color="var(--hj-success-text)" />}>
            Every device signed in to your account has been signed out. Sign in with your new password; if you use two-step sign-in, you
            still need your code.
          </AuthHeading>
          <Button component={Link} to="/login" className="hj-auth-submit" fullWidth>
            Sign in
          </Button>
        </div>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title={heading} below={back}>
      <form className="hj-auth-form" onSubmit={submit}>
        <AuthHeading title={heading} icon={<IconLockCheck size={26} stroke={1.6} />}>
          {email ? (
            <>
              For the account <b style={{ overflowWrap: 'anywhere' }}>{email}</b>. You sign in with this email afterwards.
            </>
          ) : (
            'You sign in with your new password afterwards.'
          )}
        </AuthHeading>
        <ErrorNote>{error}</ErrorNote>
        {/* Lets password managers save the new password under the right account. */}
        <input type="email" name="username" autoComplete="username" value={email} readOnly hidden />
        <AuthField
          password
          icon={<IconLock size={18} stroke={1.7} aria-hidden />}
          label="New password"
          description="At least 12 characters. A short sentence is easy to remember and hard to guess."
          value={next}
          onChange={(e) => setNext(e.currentTarget.value)}
          required
          autoFocus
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
          Save new password
        </Button>
      </form>
    </AuthLayout>
  );
}
