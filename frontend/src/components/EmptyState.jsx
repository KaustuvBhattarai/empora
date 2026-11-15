import { Button, Stack, Text, ThemeIcon } from '@mantine/core';
import { IconInbox } from '@tabler/icons-react';
import { Link } from 'react-router-dom';

/**
 * Empty states say what is missing and offer the next step (audit 03 FBK-2).
 * `size`: 'page' (default, a whole page or list), 'card' (inside a panel) or 'inline' (one quiet line).
 * `action`: `{ label, onClick }` or `{ label, to }` (a link), optional `variant`, or any element.
 */
export function EmptyState({ title, hint, action, icon, compact, size }) {
  const variant = size ?? (compact ? 'card' : 'page');
  const act = renderAction(action, variant);
  if (variant === 'inline')
    return (
      <Text size="sm" c="dimmed" py="xs">
        {title}
        {hint ? ` ${hint}` : ''}
        {act ? <> {act}</> : null}
      </Text>
    );
  return (
    <Stack
      align="center"
      gap={6}
      ta="center"
      py={variant === 'card' ? 'lg' : 48}
      px="md"
      style={{
        border: variant === 'page' ? '1px dashed var(--hj-line)' : undefined,
        borderRadius: 'var(--hj-radius-container)',
      }}
    >
      <ThemeIcon variant="light" color="gray" size={variant === 'card' ? 36 : 40} radius="md" aria-hidden>
        {icon ?? <IconInbox size={20} stroke={1.6} />}
      </ThemeIcon>
      <Text fw={600} mt={4}>
        {title}
      </Text>
      {hint ? (
        <Text c="dimmed" size="sm" maw={460}>
          {hint}
        </Text>
      ) : null}
      {act ? <div style={{ marginTop: 6 }}>{act}</div> : null}
    </Stack>
  );
}

function renderAction(action, variant) {
  if (!action) return null;
  if (!action.label) return action;
  const size = variant === 'inline' ? 'compact-sm' : 'sm';
  const variantName = action.variant ?? (variant === 'inline' ? 'subtle' : 'filled');
  if (action.to)
    return (
      <Button component={Link} to={action.to} size={size} variant={variantName}>
        {action.label}
      </Button>
    );
  return (
    <Button size={size} variant={variantName} onClick={action.onClick}>
      {action.label}
    </Button>
  );
}
