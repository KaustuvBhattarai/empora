import { Box, Group, SimpleGrid, Stack, Text, Title } from '@mantine/core';

/**
 * Form building blocks (audit 03 FRM-1 to FRM-3): sections that say what a group of fields is for, a responsive grid
 * instead of fixed pixel widths, and an action row that can stay in view at the bottom of a long form. Fields
 * themselves stay Mantine inputs with a visible `label`, a `description` for help and an `error` for validation
 * (lib/errors fieldErrors turns a server response into those).
 */

/** A titled group of fields with an optional one-line purpose. Renders a heading (`order`, default 3). */
export function FormSection({ title, description, order = 3, children, actions }) {
  return (
    <Box component="section" mb="lg">
      {title ? (
        <Group justify="space-between" align="flex-end" mb={description ? 4 : 'sm'} wrap="wrap" gap="xs">
          <Title order={order} fz={order <= 2 ? 'lg' : 'md'} fw={600}>
            {title}
          </Title>
          {actions}
        </Group>
      ) : null}
      {description ? (
        <Text size="sm" c="dimmed" mb="sm" maw={680}>
          {description}
        </Text>
      ) : null}
      <Stack gap="sm">{children}</Stack>
    </Box>
  );
}

/** Fields side by side on wide screens, one per row on phones. `cols`: columns from the small breakpoint up. */
export function FormGrid({ cols = 2, children, spacing = 'md' }) {
  return (
    <SimpleGrid cols={{ base: 1, sm: Math.min(cols, 2), md: cols }} spacing={spacing} verticalSpacing="sm">
      {children}
    </SimpleGrid>
  );
}

/**
 * The form's buttons, primary last (on the right). `sticky` keeps them in view at the bottom of a long form or
 * drawer; `note` says what happens after submitting or why the button is disabled.
 */
export function FormActions({ children, sticky, note }) {
  return (
    <Group
      justify={note ? 'space-between' : 'flex-end'}
      gap="sm"
      wrap="wrap"
      py="sm"
      mt="md"
      style={
        sticky
          ? {
              position: 'sticky',
              bottom: 0,
              zIndex: 2,
              background: 'var(--hj-surface)',
              borderTop: '1px solid var(--hj-line)',
            }
          : undefined
      }
    >
      {note ? (
        <Text size="sm" c="dimmed" style={{ flex: '1 1 240px' }}>
          {note}
        </Text>
      ) : null}
      <Group gap="sm" wrap="wrap" justify="flex-end">
        {children}
      </Group>
    </Group>
  );
}
