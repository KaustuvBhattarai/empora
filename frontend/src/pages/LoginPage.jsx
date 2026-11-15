import { Alert, Anchor, Button, PasswordInput, Stack, Text, TextInput, Title } from '@mantine/core';
import { IconAlertCircle, IconArrowLeft } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { auth as authApi } from '../api';
import { useAuth } from '../auth/AuthProvider';
import { AuthLayout } from '../components/AuthLayout';
import { signInError } from '../lib/errors';
import { toast } from '../lib/toast';

function ErrorNote({ children }) {
  if (!children) return null;
  return (
    <Alert role="alert" color="red" variant="light" radius="md" icon={<IconAlertCircle size={18} stroke={1.8} />}>
      {children}
    </Alert>
  );
}

/** Notices Caps Lock while a password is typed, so a wrong password has an explanation before it is sent. */
function useCapsLock() {
  const [on, setOn] = useState(false);
  const watch = (e) => {
    if (typeof e.getModifierState === 'function') setOn(e.getModifierState('CapsLock'));
  };
  return [on, { onKeyDown: watch, onKeyUp: watch, onBlur: () => setOn(false) }];
}

/**
 * Sign in (BRIEF §4.6, audit 03 §2.12): email and password, then the authenticator code or a recovery code when the
 * account has two-step sign-in. Workers may sign in with their employee code and the PIN HR gave them, or their password
 * (docs/industrial-baseline.md §5); the same rules and the same second step apply. The flows are the existing ones in
 * auth/AuthProvider (login, loginWithCode, completeTwoFactor); this page never handles a token. Errors are said in plain
 * words (lib/errors signInError). Nothing about the company or the server is shown before sign-in. "Forgot password?"
 * leads to the e-mailed reset link (pages/ForgotPasswordPage), only in the email mode and only where the server sends
 * e-mail; with the employee code, or without e-mail, HR resets the PIN or password
 * (docs/security/remediation/account-recovery.md).
 */
export default function LoginPage() {
  const { user, login, loginWithCode, completeTwoFactor, loading } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const [email, setEmail] = useState('');
  const [byCode, setByCode] = useState(false);
  const [employeeCode, setEmployeeCode] = useState('');
  const [companyCode, setCompanyCode] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [challenge, setChallenge] = useState(null);
  const [code, setCode] = useState('');
  const [useRecovery, setUseRecovery] = useState(false);
  const [capsLock, capsProps] = useCapsLock();
  const [resetByEmail, setResetByEmail] = useState(false);

  useEffect(() => {
    let live = true;
    authApi
      .recovery()
      .then((r) => live && setResetByEmail(!!r.byEmail))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, []);

  const next = (u) => (u.mustChangePassword ? '/change-password' : u.mustSetUpTwoFactor ? '/setup-two-step' : (loc.state?.from ?? '/'));
  if (!loading && user) return <Navigate to={next(user)} replace />;

  const backToPassword = () => {
    setChallenge(null);
    setPassword('');
    setCode('');
    setUseRecovery(false);
  };

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (challenge) {
        const r = await completeTwoFactor(challenge, code.trim());
        if (r.usedRecoveryCode)
          toast.info(
            'That recovery code is now used up. Make new ones under My profile, Sign-in security if you are running low.',
            'Signed in with a recovery code',
          );
        nav(next(r.user), { replace: true });
        return;
      }
      const r = byCode ? await loginWithCode(companyCode.trim(), employeeCode.trim(), password) : await login(email.trim(), password);
      if ('twoFactorRequired' in r) {
        setChallenge(r.challenge);
        setCode('');
        return;
      }
      nav(next(r), { replace: true });
    } catch (err) {
      const m = signInError(err, challenge ? 'code' : 'password');
      setError(m.message);
      // An expired or used-up challenge means starting again from the password.
      if (challenge && m.restart) backToPassword();
    } finally {
      setBusy(false);
    }
  };

  if (challenge) {
    return (
      <AuthLayout title="Two-step sign-in">
        <Stack gap="lg" component="form" onSubmit={submit}>
          <Anchor
            component="button"
            type="button"
            size="sm"
            c="dimmed"
            onClick={() => {
              backToPassword();
              setError(null);
            }}
            style={{ display: 'inline-flex', alignItems: 'center', gap: 4, alignSelf: 'flex-start' }}
          >
            <IconArrowLeft size={15} stroke={1.8} aria-hidden />
            Back
          </Anchor>
          <div>
            <Title order={1} fz={24}>
              Two-step sign-in
            </Title>
            <Text c="dimmed" size="sm" mt={6}>
              {useRecovery
                ? 'Type one of the recovery codes you saved when you turned on two-step sign-in. Each code works once.'
                : 'Open your authenticator app and type the 6-digit code it shows for Hajiri.'}
            </Text>
          </div>
          <ErrorNote>{error}</ErrorNote>
          {useRecovery ? (
            <TextInput
              key="recovery"
              label="Recovery code"
              placeholder="XXXX-XXXX-XXXX"
              value={code}
              onChange={(e) => setCode(e.currentTarget.value)}
              required
              autoFocus
              size="md"
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              classNames={{ input: 'mono' }}
            />
          ) : (
            <TextInput
              key="code"
              label="6-digit code"
              placeholder="123 456"
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={7}
              value={code}
              onChange={(e) => setCode(e.currentTarget.value.replace(/[^\d ]/g, ''))}
              required
              autoFocus
              size="md"
              classNames={{ input: 'mono' }}
              styles={{ input: { letterSpacing: '0.12em' } }}
            />
          )}
          <Button type="submit" loading={busy} size="md" fullWidth>
            Verify and continue
          </Button>
          <Anchor
            component="button"
            type="button"
            size="sm"
            onClick={() => {
              setUseRecovery(!useRecovery);
              setCode('');
              setError(null);
            }}
            style={{ alignSelf: 'flex-start' }}
          >
            {useRecovery ? 'Use the code from my authenticator app' : 'Lost your phone? Use a recovery code'}
          </Anchor>
          <Text size="xs" c="dimmed">
            No phone and no recovery codes? Ask your administrator to reset your two-step sign-in.
          </Text>
        </Stack>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title="Sign in">
      <Stack gap="lg" component="form" onSubmit={submit}>
        <div>
          <Title order={1} fz={24}>
            Sign in
          </Title>
          <Text c="dimmed" size="sm" mt={6}>
            {byCode
              ? 'Use your employee code and the PIN HR gave you, or your Hajiri password.'
              : 'Use your work email and your Hajiri password.'}
          </Text>
        </div>
        <ErrorNote>{error}</ErrorNote>
        {byCode ? (
          <>
            <TextInput
              key="employee-code"
              label="Employee code"
              autoComplete="username"
              autoCapitalize="characters"
              spellCheck={false}
              value={employeeCode}
              onChange={(e) => setEmployeeCode(e.currentTarget.value)}
              required
              autoFocus
              size="md"
              classNames={{ input: 'mono' }}
            />
            <TextInput
              label="Company code"
              description="Only if your employee code is used in more than one company."
              autoCapitalize="characters"
              spellCheck={false}
              value={companyCode}
              onChange={(e) => setCompanyCode(e.currentTarget.value)}
              size="md"
              inputWrapperOrder={['label', 'input', 'description', 'error']}
            />
          </>
        ) : (
          <TextInput
            key="email"
            label="Work email"
            type="email"
            placeholder="name@company.com"
            autoComplete="username"
            inputMode="email"
            autoCapitalize="none"
            spellCheck={false}
            value={email}
            onChange={(e) => setEmail(e.currentTarget.value)}
            required
            autoFocus
            size="md"
          />
        )}
        <PasswordInput
          label={byCode ? 'PIN or password' : 'Password'}
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.currentTarget.value)}
          required
          size="md"
          visibilityToggleButtonProps={{ 'aria-label': 'Show password' }}
          visibilityToggleFocusable
          description={capsLock ? 'Caps Lock is on.' : undefined}
          inputWrapperOrder={['label', 'input', 'description', 'error']}
          {...capsProps}
        />
        <Button type="submit" loading={busy} size="md" fullWidth>
          Sign in
        </Button>
        <Anchor
          component="button"
          type="button"
          size="sm"
          onClick={() => {
            setByCode(!byCode);
            setPassword('');
            setError(null);
          }}
          style={{ alignSelf: 'flex-start' }}
        >
          {byCode ? 'Sign in with your work email instead' : 'No work email? Sign in with your employee code'}
        </Anchor>
        {/* The e-mailed link only in the email mode: with the employee code there is no e-mail form, HR resets. */}
        {!byCode && resetByEmail ? (
          <Anchor component={Link} to="/forgot-password" size="sm" style={{ alignSelf: 'flex-start' }}>
            Forgot password?
          </Anchor>
        ) : (
          <Text size="sm" c="dimmed">
            {byCode
              ? 'Forgot your PIN or password? Ask your HR team to reset it.'
              : 'Forgot your password? Ask your HR team to reset it.'}
          </Text>
        )}
      </Stack>
    </AuthLayout>
  );
}
