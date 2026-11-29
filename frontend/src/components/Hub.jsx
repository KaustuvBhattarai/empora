import { Button, Group, Menu, Stack, Text, Title } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { IconCheck, IconChevronDown } from '@tabler/icons-react';
import { useMemo, useState } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { PHONE } from '../lib/media';
import { breadcrumbsFor, canOpen, findPage, pageTitle, siblingsOf } from '../lib/navigation';
import { rigoBreadcrumbs, rigoTitle } from '../lib/rigoNav';
import { useAccess } from '../lib/useAccess';
import { HubSlotsContext } from './embedded';
import { Breadcrumbs } from './PageHeader';

/**
 * Several pages that share a base address (/attendance, /attendance/exceptions, …). Which page an address shows, its
 * title, description, breadcrumbs and sibling pages all come from lib/navigation, so the hub, the sidebar and the
 * route guards agree. There is no row of tabs: on wide screens the sidebar lists the sibling pages, and on phones a
 * menu under the title does (audit 03 NAV-1, NAV-2, MOB-2). Nothing scrolls sideways.
 *
 * `pages`: `[{ path, element }]`, in the order to fall back in when an address is closed to this person.
 */
export function Hub({ pages }) {
  const ctx = useAccess();
  const loc = useLocation();
  const phone = useMediaQuery(PHONE, false, { getInitialValueInEffect: false });
  const [desc, setDesc] = useState(null);
  const [actions, setActions] = useState(null);
  const slots = useMemo(() => ({ desc, actions }), [desc, actions]);
  const path = loc.pathname.length > 1 ? loc.pathname.replace(/\/+$/, '') : loc.pathname;
  const own = pages.find((p) => p.path === path);
  if (!own || !canOpen(path, ctx)) {
    const first = pages.find((p) => canOpen(p.path, ctx));
    return <Navigate to={first ? first.path : '/'} replace />;
  }
  const hit = findPage(path);
  const siblings = siblingsOf(path, ctx);
  return (
    <>
      <Stack component="header" gap={0} mb={24}>
        <Breadcrumbs items={rigoBreadcrumbs(path, `${loc.search}${loc.hash}`, ctx) ?? breadcrumbsFor(path, ctx)} />
        <Group justify="space-between" align="flex-end" wrap="wrap" gap="md">
          <Stack gap={4} style={{ minWidth: 0, flex: '1 1 320px' }}>
            {/* The same large title as PageHeader. */}
            <Title order={1} fz={{ base: 26, sm: 28 }}>
              {rigoTitle(path, `${loc.search}${loc.hash}`) ?? pageTitle(hit?.page)}
            </Title>
            <div className="hj-page-desc" ref={setDesc} />
            {hit?.page.description ? (
              <Text className="hj-page-desc-default" c="dimmed" size="sm" maw={720}>
                {hit.page.description}
              </Text>
            ) : null}
          </Stack>
          <div className="hj-page-actions" ref={setActions} />
        </Group>
        {phone && siblings.length > 1 ? <SiblingMenu module={hit.module} pages={siblings} current={path} /> : null}
      </Stack>
      <HubSlotsContext.Provider value={slots}>
        <div className="hj-embedded">{own.element}</div>
      </HubSlotsContext.Provider>
    </>
  );
}

/** On phones: the other pages of this part of the app, one tap away. */
function SiblingMenu({ module, pages, current }) {
  const at = pages.findIndex((p) => p.path === current);
  return (
    <Menu position="bottom-start" width="target">
      <Menu.Target>
        <Button
          variant="default"
          fullWidth
          mt="md"
          justify="space-between"
          rightSection={<IconChevronDown size={16} stroke={1.8} aria-hidden />}
        >
          {at >= 0 ? (
            <span style={{ display: 'inline-flex', gap: 8, alignItems: 'baseline' }}>
              <span>{pages[at].label}</span>
              {/* On a gray fill, secondary text is the darker step: the muted one falls under 4.5:1 there. */}
              <span style={{ color: 'var(--hj-text-2)', fontWeight: 400, fontSize: 'var(--mantine-font-size-xs)' }}>
                {`${at + 1} of ${pages.length} in ${module.label}`}
              </span>
            </span>
          ) : (
            `Pages in ${module.label}`
          )}
        </Button>
      </Menu.Target>
      <Menu.Dropdown>
        {pages.map((p) => (
          <Menu.Item
            key={p.path}
            component={Link}
            to={p.path}
            aria-current={p.path === current ? 'page' : undefined}
            leftSection={p.path === current ? <IconCheck size={15} stroke={2} /> : <span style={{ width: 15, display: 'inline-block' }} />}
          >
            {p.label}
          </Menu.Item>
        ))}
      </Menu.Dropdown>
    </Menu>
  );
}
