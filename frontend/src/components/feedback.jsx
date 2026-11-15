import { Alert, Button, Center, Group, Loader, Skeleton, Stack, Text, ThemeIcon, Title } from '@mantine/core';
import { IconAlertTriangle, IconCircleCheck, IconHome, IconLock, IconRefresh } from '@tabler/icons-react';
import { Link } from 'react-router-dom';
import { roleList } from '../lib/access';
import { loadError } from '../lib/errors';

/**
 * Loading, error, success and "not available" states, so every page says the same thing the same way
 * (audit 03 FBK-1, FBK-3, NAV-11). Empty states are in EmptyState.jsx.
 */

/** A whole page is on its way (route changes, waiting for access facts). */
export function PageLoader({ label = 'Loading' }) {
  return (
    <Center h="50vh" aria-busy="true">
      <Loader size="sm" aria-label={label} />
    </Center>
  );
}

/** Content is on its way: a few skeleton lines shaped like a list, announced once to screen readers. */
export function LoadingState({ label = 'Loading', lines = 4, height = 44 }) {
  return (
    <Stack gap={8} aria-busy="true" aria-live="polite">
      <span className="hj-visually-hidden">{label}…</span>
      {Array.from({ length: lines }, (_, i) => (
        <Skeleton key={i} height={height} radius="md" width={i === lines - 1 ? '70%' : '100%'} />
      ))}
    </Stack>
  );
}

/**
 * Something could not load. Says what failed in plain words, and offers to try again.
 * `error`: an ApiError, an Error or a message. `title`: what could not load ("Could not load the pay runs").
 */
export function ErrorState({ error, title = 'This could not be loaded', onRetry, compact }) {
  return (
    <Alert
      role="alert"
      variant="light"
      color="red"
      radius="lg"
      icon={<IconAlertTriangle size={18} stroke={1.8} />}
      title={title}
      py={compact ? 'xs' : 'sm'}
    >
      <Stack gap={8} align="flex-start">
        <Text size="sm">{loadError(error)}</Text>
        {onRetry ? (
          <Button size="compact-sm" variant="default" leftSection={<IconRefresh size={14} stroke={1.8} />} onClick={onRetry}>
            Try again
          </Button>
        ) : null}
      </Stack>
    </Alert>
  );
}

/** A finished step: what happened, and what comes next. `action`: `{ label, to }` or `{ label, onClick }`. */
export function SuccessState({ title, hint, action }) {
  return (
    <Stack align="center" gap={6} ta="center" py={40} px="md" role="status">
      <ThemeIcon variant="light" color="brand" size={44} radius="xl" aria-hidden>
        <IconCircleCheck size={24} stroke={1.8} />
      </ThemeIcon>
      <Title order={2} fz="lg" mt={4}>
        {title}
      </Title>
      {hint ? (
        <Text c="dimmed" size="sm" maw={460}>
          {hint}
        </Text>
      ) : null}
      {action ? (
        action.to ? (
          <Button component={Link} to={action.to} mt="xs">
            {action.label}
          </Button>
        ) : (
          <Button mt="xs" onClick={action.onClick}>
            {action.label}
          </Button>
        )
      ) : null}
    </Stack>
  );
}

/**
 * A page this person cannot open (audit 03 NAV-11): a heading, the reason, who can open it, and the way home.
 * `reason`: 'role' (with `roles`, the roles that can) or 'employee' (the page shows one's own records).
 */
export function NotAvailable({ reason = 'role', roles }) {
  const title = reason === 'employee' ? 'This page is for employees' : 'This page is not available to you';
  const hint =
    reason === 'employee'
      ? 'It shows your own records, and your account is not linked to an employee record. Ask HR to link it if you work here.'
      : `It is for ${roles?.length ? roleList(roles, 'or') : 'other roles'}. If you need it for your work, ask HR or your administrator for access.`;
  return (
    <Stack align="center" gap={8} ta="center" py={64} px="md">
      <ThemeIcon variant="light" color="gray" size={44} radius="xl" aria-hidden>
        <IconLock size={22} stroke={1.8} />
      </ThemeIcon>
      <Title order={1} fz={22} mt={4}>
        {title}
      </Title>
      <Text c="dimmed" size="sm" maw={480}>
        {hint}
      </Text>
      <Group mt="sm">
        <Button component={Link} to="/" leftSection={<IconHome size={16} stroke={1.8} />}>
          Go to your home page
        </Button>
      </Group>
    </Stack>
  );
}
