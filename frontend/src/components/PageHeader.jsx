import { Group, Stack, Text, Title } from '@mantine/core';
import { IconChevronRight } from '@tabler/icons-react';
import { createPortal } from 'react-dom';
import { Link, useLocation } from 'react-router-dom';
import { breadcrumbsFor, canOpen, findPage } from '../lib/navigation';
import { rigoBreadcrumbs } from '../lib/rigoNav';
import { useAccess, useDocumentTitle } from '../lib/useAccess';
import { useHubSlots } from './embedded';
import { SkyStrip, useSky } from './sky/SkyStrip';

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
 * - `greeting`: the home pages' form, a strip of this hour's sky with the title, the date and the actions on it.
 *
 * Inside a hub, the hub draws the header; this component then only hands its subtitle and actions to it.
 */
export function PageHeader({ title, subtitle, actions, back, documentTitle, greeting = false }) {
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

  // Pages of the HR menu are placed as Rigo places them (module, then group); the others by lib/navigation.
  const crumbs = rigoBreadcrumbs(loc.pathname, `${loc.search}${loc.hash}`, ctx) ?? breadcrumbsFor(loc.pathname, ctx);
  if (back && canOpen(back.to, ctx) && !crumbs.some((c) => c.to === back.to)) crumbs.push({ label: back.label, to: back.to });
  const description = subtitle ?? findPage(loc.pathname)?.page.description;
  if (greeting) return <Greeting title={title} subtitle={description} actions={actions} />;
  return (
    <Stack gap={0} mb={24} component="header">
      <Breadcrumbs items={crumbs} />
      <Group justify="space-between" align="flex-end" wrap="wrap" gap="md">
        <Stack gap={4} style={{ minWidth: 0, flex: '1 1 320px' }}>
          {/* A large title, as in Apple's apps: 28 px, tightening as it grows (styles.css). */}
          <Title order={1} fz={{ base: 26, sm: 28 }}>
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
 * The top of a home page: the sky over Nepal at this hour (components/sky, the same sky as the sign-in screen) as a
 * wide strip, with the greeting (the page's h1), the date and the page's main actions on it. The words stay on the
 * plain side of the strip; the sun, the ridge and the clouds keep to the other side.
 */
function Greeting({ title, subtitle, actions }) {
  const scene = useSky();
  return (
    // The plain colour under the sky is its harder stop for the words, so a contrast check reads the worst case.
    <header
      className="hj-greeting"
      data-tone={scene.sky.tone}
      style={{ backgroundColor: scene.sky.strip[scene.sky.tone === 'dark' ? 1 : 0] }}
    >
      <SkyStrip scene={scene} />
      <div className="hj-greeting-words">
        <Title order={1}>{title}</Title>
        {subtitle ? <p>{subtitle}</p> : null}
      </div>
      {actions ? <div className="hj-greeting-actions">{actions}</div> : null}
    </header>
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
