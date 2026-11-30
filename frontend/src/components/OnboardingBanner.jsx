import { Anchor, Group, Text } from '@mantine/core';
import { Link, useLocation } from 'react-router-dom';
import { useAuth } from '../auth/AuthProvider';
import { onboardingBanner } from '../auth/gates';

/** HR or an administrator whose own onboarding is pending: they keep working, and this reminds them to finish it. */
export function OnboardingBanner() {
  const { user } = useAuth();
  const loc = useLocation();
  if (!onboardingBanner(user) || loc.pathname === '/onboarding') return null;
  return (
    <Group gap={8} wrap="wrap" px="md" py={8} role="status" style={{ borderBottom: '1px solid var(--hj-line-soft)' }}>
      <span className="hj-dot" style={{ background: 'var(--hj-warning-text)' }} aria-hidden />
      <Text size="sm">Your own onboarding is not finished.</Text>
      <Anchor component={Link} to="/onboarding" size="sm">
        Finish it now
      </Anchor>
    </Group>
  );
}
