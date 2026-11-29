import { Button, Text } from '@mantine/core';
import { IconInbox } from '@tabler/icons-react';
import { Link } from 'react-router-dom';

/**
 * Empty states say what is missing and offer the next step (audit 03 FBK-2), as a quiet composition: the symbol of what
 * is missing in soft rings of fill (styles.css, .hj-empty), a title, one line of help and the action.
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
    <div className="hj-empty" data-size={variant}>
      <div className="hj-empty-art" aria-hidden>
        {icon ?? <IconInbox />}
      </div>
      <Text className="hj-empty-title" fw={600} fz={variant === 'card' ? 'md' : 'lg'}>
        {title}
      </Text>
      {hint ? (
        <Text className="hj-empty-hint" c="dimmed" size="sm" maw={440}>
          {hint}
        </Text>
      ) : null}
      {act ? <div className="hj-empty-action">{act}</div> : null}
    </div>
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
