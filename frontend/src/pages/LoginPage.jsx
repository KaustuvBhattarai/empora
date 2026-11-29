import { Alert, Anchor, Button, Text } from '@mantine/core';
import {
  IconAlertCircle,
  IconArrowLeft,
  IconBuilding,
  IconClockHour4,
  IconId,
  IconKey,
  IconLock,
  IconMail,
  IconShieldLock,
} from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { auth as authApi } from '../api';
import { useAuth } from '../auth/AuthProvider';
import { AuthField, AuthHeading, AuthLayout } from '../components/AuthLayout';
import { signInError } from '../lib/errors';
import { toast } from '../lib/toast';

const FIELD_ICON = { size: 18, stroke: 1.7, 'aria-hidden': true };

/** Why the person is back here, when they did not sign out themselves (UX-014): RequireRole passes the reason. */
const ENDED = {
  idle: 'You were signed out after an hour without activity, to keep your information safe. Sign in again to continue where you were.',
  expired: 'Your session has ended. Sign in again to continue where you were.',
};

function ErrorNote({ children }) {
  if (!children) return null;
  return (
    <Alert role="alert" color="red" variant="light" icon={<IconAlertCircle size={18} stroke={1.8} />}>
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
        <form className="hj-auth-form" onSubmit={submit}>
          <Anchor
            component="button"
            type="button"
            size="sm"
            className="hj-auth-back"
            onClick={() => {
              backToPassword();
              setError(null);
            }}
          >
            <IconArrowLeft size={15} stroke={1.8} aria-hidden />
            Back
          </Anchor>
          <AuthHeading title="Two-step sign-in" icon={<IconShieldLock size={26} stroke={1.6} />}>
            {useRecovery
              ? 'Type one of the recovery codes you saved when you turned on two-step sign-in. Each code works once.'
              : 'Open your authenticator app and type the 6-digit code it shows for Empora.'}
          </AuthHeading>
          <ErrorNote>{error}</ErrorNote>
          {useRecovery ? (
            <AuthField
              key="recovery"
              icon={<IconKey {...FIELD_ICON} />}
              label="Recovery code"
              value={code}
              onChange={(e) => setCode(e.currentTarget.value)}
              required
              autoFocus
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              classNames={{ input: 'mono' }}
            />
          ) : (
            <AuthField
              key="code"
              icon={<IconShieldLock {...FIELD_ICON} />}
              label="6-digit code"
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={7}
              value={code}
              onChange={(e) => setCode(e.currentTarget.value.replace(/[^\d ]/g, ''))}
              required
              autoFocus
              classNames={{ input: 'mono' }}
              styles={{ input: { letterSpacing: '0.12em' } }}
            />
          )}
          <Button type="submit" loading={busy} className="hj-auth-submit" fullWidth>
            Verify and continue
          </Button>
          <Anchor
            component="button"
            type="button"
            size="sm"
            className="hj-auth-link"
            onClick={() => {
              setUseRecovery(!useRecovery);
              setCode('');
              setError(null);
            }}
          >
            {useRecovery ? 'Use the code from my authenticator app' : 'Lost your phone? Use a recovery code'}
          </Anchor>
          <Text size="xs" className="hj-auth-note">
            No phone and no recovery codes? Ask your administrator to reset your two-step sign-in.
          </Text>
        </form>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title="Sign in">
      <form className="hj-auth-form" onSubmit={submit}>
        <AuthHeading title="Sign in to Empora">
          {byCode
            ? 'Use your employee code and the PIN HR gave you, or your Empora password.'
            : 'Use your work email and your Empora password.'}
        </AuthHeading>
        {ENDED[loc.state?.reason] && !error ? (
          <Alert role="status" color="blue" variant="light" icon={<IconClockHour4 size={18} stroke={1.8} />}>
            {ENDED[loc.state.reason]}
          </Alert>
        ) : null}
        <ErrorNote>{error}</ErrorNote>
        {byCode ? (
          <>
            <AuthField
              key="employee-code"
              icon={<IconId {...FIELD_ICON} />}
              label="Employee code"
              autoComplete="username"
              autoCapitalize="characters"
              spellCheck={false}
              value={employeeCode}
              onChange={(e) => setEmployeeCode(e.currentTarget.value)}
              required
              autoFocus
              classNames={{ input: 'mono' }}
            />
            <AuthField
              icon={<IconBuilding {...FIELD_ICON} />}
              label="Company code"
              description="Only if your employee code is used in more than one company."
              autoCapitalize="characters"
              spellCheck={false}
              value={companyCode}
              onChange={(e) => setCompanyCode(e.currentTarget.value)}
            />
          </>
        ) : (
          <AuthField
            key="email"
            icon={<IconMail {...FIELD_ICON} />}
            label="Work email"
            type="email"
            autoComplete="username"
            inputMode="email"
            autoCapitalize="none"
            spellCheck={false}
            value={email}
            onChange={(e) => setEmail(e.currentTarget.value)}
            required
            autoFocus
          />
        )}
        <AuthField
          password
          icon={<IconLock {...FIELD_ICON} />}
          label={byCode ? 'PIN or password' : 'Password'}
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.currentTarget.value)}
          required
          visibilityToggleButtonProps={{ 'aria-label': 'Show password' }}
          visibilityToggleFocusable
          description={capsLock ? 'Caps Lock is on.' : undefined}
          {...capsProps}
        />
        {/* The e-mailed link only in the email mode: with the employee code there is no e-mail form, HR resets. */}
        {!byCode && resetByEmail ? (
          <Anchor component={Link} to="/forgot-password" size="sm" className="hj-auth-forgot">
            Forgot password?
          </Anchor>
        ) : (
          <Text size="sm" className="hj-auth-note" ta="center">
            {byCode ? 'Forgot your PIN or password? Ask your HR team to reset it.' : 'Forgot your password? Ask your HR team to reset it.'}
          </Text>
        )}
        <Button type="submit" loading={busy} className="hj-auth-submit" fullWidth>
          Sign in
        </Button>
        <div className="hj-auth-or" role="presentation">
          <span>or</span>
        </div>
        <Button
          type="button"
          variant="default"
          className="hj-auth-alt"
          fullWidth
          leftSection={byCode ? <IconMail {...FIELD_ICON} /> : <IconId {...FIELD_ICON} />}
          onClick={() => {
            setByCode(!byCode);
            setPassword('');
            setError(null);
          }}
        >
          {byCode ? 'Sign in with your work email' : 'Sign in with your employee code'}
        </Button>
      </form>
    </AuthLayout>
  );
}
