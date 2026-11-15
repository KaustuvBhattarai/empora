import { Alert, Anchor, Button, Loader, Stack, Text, TextInput, Title } from '@mantine/core';
import { IconAlertCircle } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { auth as authApi } from '../api';
import { AuthLayout } from '../components/AuthLayout';
import { resetError } from '../lib/recovery';

/**
 * "Forgot password?" (docs/security/remediation/account-recovery.md): the person types their work e-mail and, if it
 * belongs to an account here, gets a link to choose a new password. The server answers the same either way, so this
 * page never says whether an account exists. Where the server sends no e-mail, and for people without a work e-mail,
 * HR resets the password from Users & roles.
 */
export default function ForgotPasswordPage() {
  const [offered, setOffered] = useState(null); // null while asking the server
  const [email, setEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [sent, setSent] = useState(null);

  useEffect(() => {
    let live = true;
    authApi
      .recovery()
      .then((r) => live && setOffered(!!r.byEmail))
      .catch(() => live && setOffered(false));
    return () => {
      live = false;
    };
  }, []);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await authApi.forgotPassword(email.trim());
      setSent(r.message);
    } catch (err) {
      setError(resetError(err).message);
    } finally {
      setBusy(false);
    }
  };

  const back = (
    <Anchor component={Link} to="/login" size="sm" c="dimmed">
      Back to sign in
    </Anchor>
  );

  if (offered === null) {
    return (
      <AuthLayout title="Forgot password" below={back}>
        <Stack align="center" py="xl">
          <Loader size="sm" aria-label="Loading" />
        </Stack>
      </AuthLayout>
    );
  }

  if (!offered) {
    return (
      <AuthLayout title="Forgot password" below={back}>
        <Stack gap="md">
          <Title order={1} fz={24}>
            Forgot your password?
          </Title>
          <Text size="sm" c="dimmed">
            Ask your HR team to reset it. They give you a temporary password or a link, each good for one use, and you then choose your own
            password.
          </Text>
        </Stack>
      </AuthLayout>
    );
  }

  if (sent) {
    return (
      <AuthLayout title="Check your email" below={back}>
        <Stack gap="md">
          <Title order={1} fz={24}>
            Check your email
          </Title>
          <Text size="sm" c="dimmed">
            {sent}
          </Text>
        </Stack>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title="Forgot password" below={back}>
      <Stack gap="lg" component="form" onSubmit={submit}>
        <div>
          <Title order={1} fz={24}>
            Forgot your password?
          </Title>
          <Text c="dimmed" size="sm" mt={6}>
            Type your work email. If it belongs to an account here, we send it a link to choose a new password.
          </Text>
        </div>
        {error ? (
          <Alert role="alert" color="red" variant="light" radius="md" icon={<IconAlertCircle size={18} stroke={1.8} />}>
            {error}
          </Alert>
        ) : null}
        <TextInput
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
        <Button type="submit" loading={busy} size="md" fullWidth>
          Send reset link
        </Button>
        <Text size="xs" c="dimmed">
          No work email, or nothing arrives? Ask your HR team: they can reset your password.
        </Text>
      </Stack>
    </AuthLayout>
  );
}
