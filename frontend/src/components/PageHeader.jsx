import { Group, Stack, Text, Title } from '@mantine/core';
import { IconChevronRight } from '@tabler/icons-react';
import { createPortal } from 'react-dom';
import { Link, useLocation } from 'react-router-dom';
import { breadcrumbsFor, canOpen, findPage } from '../lib/navigation';
import { useAccess, useDocumentTitle } from '../lib/useAccess';
import { useHubSlots } from './embedded';

/** The trail above a page title: the module, then the page above a record. Links only to pages this person opens. */
export function Breadcrumbs({ items }) {
  if (!items?.length) return null;
  return (
    <nav aria-label="Breadcrumb">
      <ol className="hj-crumbs">
        {items.map((c, i) => (
          <li key={`${c.to}-${i}`}>
            <Link to={c.to}>{c.label}</Link>
            <IconChevronRight size={13} stroke={1.8} aria-hidden />
          </li>
        ))}
      </ol>
    </nav>
  );
}

/**
 * The top of every page (audit 03 LAY-1, NAV-10, A11Y-4): breadcrumbs, the page title (the only h1), one line on what
 * the page is for, and the page's actions on the right. Sets the browser tab title.
 *
 * - `subtitle`: what the page is for or its current context. Without one, the menu's description of the page is used.
 * - `back`: `{ to, label }`, shown in the trail when the menu does not already lead there and the person can open it.
 * - `documentTitle`: the tab title when `title` is not plain text.
 *
 * Inside a hub, the hub draws the header; this component then only hands its subtitle and actions to it.
 */
export function PageHeader({ title, subtitle, actions, back, documentTitle }) {
  const slots = useHubSlots();
  const loc = useLocation();
  const ctx = useAccess();
  const embedded = slots !== null;
  const textTitle = documentTitle ?? (typeof title === 'string' ? title : null);
  useDocumentTitle(embedded ? null : textTitle, [loc.pathname, embedded]);

  if (embedded) {
    return (
      <>
        {subtitle && slots.desc
          ? createPortal(
              <Text c="dimmed" size="sm" maw={720} component="span" display="block">
                {subtitle}
              </Text>,
              slots.desc,
            )
          : null}
        {actions && slots.actions ? createPortal(actions, slots.actions) : null}
      </>
    );
  }

  const crumbs = breadcrumbsFor(loc.pathname, ctx);
  if (back && canOpen(back.to, ctx) && !crumbs.some((c) => c.to === back.to)) crumbs.push({ label: back.label, to: back.to });
  const description = subtitle ?? findPage(loc.pathname)?.page.description;
  return (
    <Stack gap={0} mb={24} component="header">
      <Breadcrumbs items={crumbs} />
      <Group justify="space-between" align="flex-end" wrap="wrap" gap="md">
        <Stack gap={4} style={{ minWidth: 0, flex: '1 1 320px' }}>
          <Title order={1} fz={{ base: 22, sm: 24 }}>
            {title}
          </Title>
          {description ? (
            <Text c="dimmed" size="sm" maw={720}>
              {description}
            </Text>
          ) : null}
        </Stack>
        {actions ? (
          <Group gap="xs" wrap="wrap">
            {actions}
          </Group>
        ) : null}
      </Group>
    </Stack>
  );
}

/**
 * A section heading inside a page: an h2 (or `order`) with an optional line of help and actions on the right.
 */
export function SectionTitle({ children, actions, hint, order = 2, id }) {
  return (
    <Group justify="space-between" align="flex-end" mb="sm" mt="xs" wrap="wrap" gap="xs">
      <div style={{ minWidth: 0 }}>
        <Title order={order} fz="md" fw={600} id={id}>
          {children}
        </Title>
        {hint ? (
          <Text size="sm" c="dimmed">
            {hint}
          </Text>
        ) : null}
      </div>
      {actions}
    </Group>
  );
}
