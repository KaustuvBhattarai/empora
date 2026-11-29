import { Anchor, Stack } from '@mantine/core';
import { IconShieldLock } from '@tabler/icons-react';
import { Navigate, useNavigate } from 'react-router-dom';
import { useAuth } from '../../auth/AuthProvider';
import { AuthHeading, AuthLayout } from '../../components/AuthLayout';
import { TwoFactorSetup } from '../../components/TwoFactorSetup';
import { toast } from '../../lib/toast';

/** The company requires two-step sign-in for this role: set it up before using Empora. */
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
        <AuthHeading title="Set up two-step sign-in" icon={<IconShieldLock size={26} stroke={1.6} />}>
          Your company asks for a second step for your role. It takes a minute and protects salaries and personal records if your password
          is ever leaked.
        </AuthHeading>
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
