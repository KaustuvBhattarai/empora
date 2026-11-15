import { Anchor, Stack, Text, Title } from '@mantine/core';
import { Navigate, useNavigate } from 'react-router-dom';
import { useAuth } from '../../auth/AuthProvider';
import { AuthLayout } from '../../components/AuthLayout';
import { TwoFactorSetup } from '../../components/TwoFactorSetup';
import { toast } from '../../lib/toast';

/** The company requires two-step sign-in for this role: set it up before using Hajiri. */
export default function TwoStepSetupPage() {
  const { user, refresh, logout } = useAuth();
  const nav = useNavigate();
  if (user && !user.mustSetUpTwoFactor) return <Navigate to="/" replace />;
  return (
    <AuthLayout
      title="Set up two-step sign-in"
      width={560}
      below={
        <Anchor
          component="button"
          type="button"
          size="sm"
          c="dimmed"
          onClick={async () => {
            await logout();
            nav('/login');
          }}
        >
          Sign out
        </Anchor>
      }
    >
      <Stack gap="lg">
        <div>
          <Title order={1} fz={24}>
            Set up two-step sign-in
          </Title>
          <Text size="sm" c="dimmed" mt={6}>
            Your company asks for a second step for your role. It takes a minute and protects salaries and personal records if your password
            is ever leaked.
          </Text>
        </div>
        <TwoFactorSetup
          onEnabled={async () => {
            await refresh();
            toast.ok('Two-step sign-in is on.');
            nav('/', { replace: true });
          }}
        />
      </Stack>
    </AuthLayout>
  );
}
