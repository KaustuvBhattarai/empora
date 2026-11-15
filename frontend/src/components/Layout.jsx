import { ActionIcon, AppShell, Box, Burger, Drawer, Group, Indicator, ScrollArea, Tooltip, UnstyledButton } from '@mantine/core';
import { useDisclosure, useMediaQuery } from '@mantine/hooks';
import { IconBell, IconSearch } from '@tabler/icons-react';
import { Suspense, useEffect, useLayoutEffect, useState } from 'react';
import { Link, Outlet, useLocation } from 'react-router-dom';
import { notifications as notifApi, workflow as workflowApi } from '../api';
import { PHONE } from '../lib/media';
import { findPage, pageTitle } from '../lib/navigation';
import { Brand } from './Brand';
import { CompanySwitcher } from './CompanySwitcher';
import { PageLoader } from './feedback';
import { AccountMenu } from './nav/AccountMenu';
import { CommandPalette, openPalette } from './nav/CommandPalette';
import { SidebarNav } from './nav/Sidebar';
import { OfflineBanner } from './OfflineBanner';
import { PopupNotices } from './relations/PopupNotices';

const SHORTCUT =
  typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || '') ? '⌘ K' : 'Ctrl K';

function Lockup({ height = 22 }) {
  return (
    <Link to="/" className="hj-lockup-link" aria-label="Hajiri home">
      <Brand height={height} decorative />
    </Link>
  );
}

/**
 * The signed-in frame (audit 03 NAV-1 to NAV-10, A11Y-2): a full-height sidebar with the grouped menu on wide
 * screens, and a compact header with search, the company switcher, notifications and the account menu. On phones the
 * menu opens in a drawer from the header. Nothing is rendered off-screen, so every focus stop is visible.
 */
export function Layout() {
  const [opened, { toggle, close }] = useDisclosure(false);
  const phone = useMediaQuery(PHONE, false, { getInitialValueInEffect: false });
  const loc = useLocation();
  const [unread, setUnread] = useState(0);
  const [pendingApprovals, setPendingApprovals] = useState(0);

  useEffect(() => {
    close();
  }, [loc.pathname, close]);

  // The tab title follows the menu's name for the page; a page with its own title (PageHeader) refines it.
  useLayoutEffect(() => {
    const hit = findPage(loc.pathname);
    const t = hit ? (hit.record ? hit.page.label : pageTitle(hit.page)) : '';
    document.title = t ? `${t} · Hajiri` : 'Hajiri';
  }, [loc.pathname]);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const r = await notifApi.list({ limit: 1 });
        if (alive) setUnread(r.unread);
      } catch {
        /* ignore */
      }
    };
    void load();
    const id = setInterval(load, 60_000);
    // Anyone can be an approver through a flow (a named person or a group member), so the count is always loaded.
    workflowApi
      .inbox()
      .then((r) => {
        if (alive) setPendingApprovals(r.items.length);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [loc.pathname]);

  const bell = (
    <Tooltip label={unread ? `Notifications: ${unread} unread` : 'Notifications'}>
      <Indicator disabled={unread === 0} size={8} offset={7} color="red" processing={false}>
        <ActionIcon
          variant="subtle"
          color="gray"
          size={36}
          component={Link}
          to="/me/notifications"
          aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'}
        >
          <IconBell size={19} stroke={1.6} />
        </ActionIcon>
      </Indicator>
    </Tooltip>
  );

  return (
    <AppShell
      layout="alt"
      header={{ height: 56 }}
      navbar={{ width: 256, breakpoint: 'sm', collapsed: { mobile: true, desktop: false } }}
      padding={0}
    >
      <a href="#main" className="hj-skip">
        Skip to content
      </a>
      <AppShell.Header className="hj-header" withBorder={false}>
        <Group h="100%" px={phone ? 'sm' : 'lg'} justify="space-between" wrap="nowrap" gap="sm">
          {phone ? (
            <Group gap={6} wrap="nowrap" style={{ minWidth: 0 }}>
              <Burger opened={opened} onClick={toggle} size="sm" aria-label={opened ? 'Close menu' : 'Open menu'} aria-expanded={opened} />
              <Lockup height={20} />
            </Group>
          ) : (
            <UnstyledButton
              className="hj-search-trigger"
              onClick={openPalette}
              aria-label="Search pages and people"
              aria-keyshortcuts="Control+K Meta+K"
            >
              <IconSearch size={16} stroke={1.8} aria-hidden />
              <span>Search pages and people</span>
              <span className="hj-kbd" aria-hidden>
                {SHORTCUT}
              </span>
            </UnstyledButton>
          )}
          <Group gap={phone ? 2 : 8} wrap="nowrap" style={{ flex: 'none' }}>
            {phone ? (
              <ActionIcon variant="subtle" color="gray" size={36} onClick={openPalette} aria-label="Search pages and people">
                <IconSearch size={19} stroke={1.6} />
              </ActionIcon>
            ) : (
              <CompanySwitcher compact />
            )}
            {bell}
            <AccountMenu />
          </Group>
        </Group>
      </AppShell.Header>

      {phone ? null : (
        <AppShell.Navbar className="hj-sidebar" withBorder={false}>
          <div className="hj-sidebar-top">
            <Lockup />
          </div>
          <AppShell.Section grow component={ScrollArea} type="hover" scrollbarSize={6}>
            <SidebarNav pendingApprovals={pendingApprovals} />
          </AppShell.Section>
        </AppShell.Navbar>
      )}

      {phone ? (
        <Drawer
          opened={opened}
          onClose={close}
          size={304}
          padding={0}
          title={<Lockup height={20} />}
          styles={{ header: { paddingInline: 16, minHeight: 56 }, body: { padding: 0 } }}
          closeButtonProps={{ 'aria-label': 'Close menu' }}
        >
          <Box px="md" pb="sm">
            <CompanySwitcher />
          </Box>
          <SidebarNav pendingApprovals={pendingApprovals} />
        </Drawer>
      ) : null}

      <AppShell.Main className="hj-main" id="main" tabIndex={-1} style={{ outline: 'none' }}>
        <OfflineBanner />
        <Suspense fallback={<PageLoader />}>
          <div className="hj-page">
            <Outlet />
          </div>
          <PopupNotices />
        </Suspense>
      </AppShell.Main>

      <CommandPalette />
    </AppShell>
  );
}
