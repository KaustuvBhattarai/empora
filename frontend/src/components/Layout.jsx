import { Box, Burger, Drawer, ScrollArea, Tooltip, UnstyledButton } from '@mantine/core';
import { useDisclosure, useMediaQuery } from '@mantine/hooks';
import { IconBell, IconSearch } from '@tabler/icons-react';
import { Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Link, Outlet, useLocation } from 'react-router-dom';
import { notifications as notifApi, workflow as workflowApi } from '../api';
import { PHONE } from '../lib/media';
import { pollAllowed } from '../lib/session';
import { APPROVALS_CHANGED } from '../lib/events';
import { findPage, pageTitle } from '../lib/navigation';
import { rigoTitle } from '../lib/rigoNav';
import { Brand } from './Brand';
import { CompanySwitcher } from './CompanySwitcher';
import { ErrorBoundary } from './ErrorBoundary';
import { PageLoader } from './feedback';
import { AccountMenu } from './nav/AccountMenu';
import { CommandPalette, openPalette } from './nav/CommandPalette';
import { SidebarNav } from './nav/Sidebar';
import { TabBar, useTabs } from './nav/TabBar';
import { OfflineBanner } from './OfflineBanner';
import { OnboardingBanner } from './OnboardingBanner';
import { PopupNotices } from './relations/PopupNotices';
import { SessionTimeout } from './SessionTimeout';
import { Tour } from './tour/Tour.jsx';
import { UnsavedChangesPrompt } from './form';

/** Dispatch this after deciding approvals, so the menu's count follows at once instead of on its next refresh. */
const REFRESH_MS = 60_000;

const SHORTCUT =
  typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || '') ? '⌘K' : 'Ctrl K';

/** The name in the sidebar, the phone toolbar and the menu: the word alone, without the icon. */
function Lockup({ height = 26 }) {
  return (
    <Link to="/" className="hj-lockup-link" aria-label="Empora home">
      <Brand height={height} icon={false} decorative />
    </Link>
  );
}

/**
 * The signed-in frame (docs/design-system.md, "The frame"). Back to front: the wallpaper; the page, a solid sheet
 * beside the sidebar; and the navigation layer floating over both as glass: the sidebar (menu, with the account row
 * at its foot) and the toolbar (search in the middle; company and notifications at the end). On phones the menu opens
 * in a drawer and the toolbar is two capsules. Nothing is rendered off-screen, so every focus stop is visible.
 */
export function Layout() {
  const [opened, { toggle, close }] = useDisclosure(false);
  const phone = useMediaQuery(PHONE, false, { getInitialValueInEffect: false });
  const loc = useLocation();
  const sheet = useRef(null);
  const [unread, setUnread] = useState(0);
  const [pendingApprovals, setPendingApprovals] = useState(0);
  // HR's sign-in notices are loading or showing: the first-run tour waits for them.
  const [noticesOpen, setNoticesOpen] = useState(true);
  // Phones with pages of their own get a tab bar at the foot, whose last button opens the menu.
  const tabs = useTabs();
  const tabbar = phone && tabs.length > 0;

  useEffect(() => {
    close();
  }, [loc.pathname, loc.search, loc.hash, close]);

  // The sheet is the scroller (styles.css, .hj-main): a new page starts at its top.
  useLayoutEffect(() => {
    if (sheet.current) sheet.current.scrollTop = 0;
  }, [loc.pathname]);

  // The tab title follows the menu's name for the page; a page with its own title (PageHeader) refines it.
  useLayoutEffect(() => {
    const hit = findPage(loc.pathname);
    const t = hit ? (hit.record ? hit.page.label : (rigoTitle(loc.pathname, `${loc.search}${loc.hash}`) ?? pageTitle(hit.page))) : '';
    document.title = t ? `${t} · Empora` : 'Empora';
  }, [loc.pathname, loc.search, loc.hash]);

  // The unread and approvals counts. They are background reads (UX-002): they do not keep an unattended session open,
  // they pause while the tab is hidden or nobody has used it for a while, and they catch up when the tab is shown.
  // Anyone can be an approver through a flow (a named person or a group member), so the approvals count is always
  // loaded, as a count (not the whole inbox), at most once a minute, and at once after a decision.
  const lastCounts = useRef(0);
  const loadCounts = useRef(() => undefined);
  useEffect(() => {
    let alive = true;
    const load = async () => {
      lastCounts.current = Date.now();
      const [n, a] = await Promise.allSettled([
        notifApi.list({ limit: 1 }, { background: true }),
        workflowApi.inboxCount({ background: true }),
      ]);
      if (!alive) return;
      if (n.status === 'fulfilled') setUnread(n.value.unread);
      if (a.status === 'fulfilled') setPendingApprovals(a.value.count);
    };
    loadCounts.current = load;
    void load();
    const id = setInterval(() => {
      if (pollAllowed()) void load();
    }, REFRESH_MS);
    const onShown = () => {
      if (!document.hidden && Date.now() - lastCounts.current > REFRESH_MS / 2) void load();
    };
    const onDecided = () => void load();
    document.addEventListener('visibilitychange', onShown);
    window.addEventListener(APPROVALS_CHANGED, onDecided);
    return () => {
      alive = false;
      clearInterval(id);
      document.removeEventListener('visibilitychange', onShown);
      window.removeEventListener(APPROVALS_CHANGED, onDecided);
    };
  }, []);
  // A move to another page refreshes the counts when they are older than half a minute (a decision made there, a
  // notification read).
  useEffect(() => {
    if (Date.now() - lastCounts.current > REFRESH_MS / 2) void loadCounts.current();
  }, [loc.pathname]);

  // A new page fades up into place (it is not re-mounted, so a hub keeps its state between tabs). Not on the first
  // load, and not when the device asks for reduced motion.
  const page = useRef(null);
  const firstShow = useRef(true);
  useEffect(() => {
    if (firstShow.current) {
      firstShow.current = false;
      return;
    }
    const el = page.current;
    if (!el || typeof el.animate !== 'function' || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return;
    el.animate(
      [
        { opacity: 0, transform: 'translateY(6px)' },
        { opacity: 1, transform: 'none' },
      ],
      {
        duration: 280,
        easing: 'cubic-bezier(0.22, 1, 0.36, 1)',
      },
    );
  }, [loc.pathname]);

  // After a move inside the app, focus goes to the new page's heading, so a screen reader announces it and Tab starts
  // from the page, not the menu (UX-011). Not on the first page load (the first Tab reaches "Skip to content"), and not
  // when focus is still on something inside the page (a tab, a filter), which a move between tabs keeps.
  const firstPage = useRef(true);
  useEffect(() => {
    if (firstPage.current) {
      firstPage.current = false;
      return undefined;
    }
    let frame = 0;
    let tries = 0;
    const kept = () => {
      const a = document.activeElement;
      return a && a !== document.body && sheet.current?.contains(a) && a.isConnected;
    };
    const focusHeading = () => {
      tries += 1;
      // The search palette or a menu is still closing (it hands focus back as it goes): wait for it.
      const overlay = document.activeElement?.closest?.('[role="dialog"], [role="menu"], [role="listbox"]');
      if (!overlay && kept()) return;
      const h = overlay ? null : sheet.current?.querySelector('h1');
      if (h) {
        if (!h.hasAttribute('tabindex')) h.setAttribute('tabindex', '-1');
        h.focus({ preventScroll: true });
        return;
      }
      if (tries < 90) frame = window.requestAnimationFrame(focusHeading);
      else if (!overlay) document.getElementById('main')?.focus({ preventScroll: true });
    };
    frame = window.requestAnimationFrame(focusHeading);
    return () => window.cancelAnimationFrame(frame);
  }, [loc.pathname]);

  const bell = (
    <Tooltip label={unread ? `Notifications: ${unread} unread` : 'Notifications'}>
      <Link
        className="hj-toolbar-button"
        to="/me/notifications"
        data-tour="notifications"
        aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'}
        style={{ position: 'relative' }}
      >
        <IconBell size={19} stroke={1.7} aria-hidden />
        {unread > 0 ? <span className="hj-bell-dot" aria-hidden /> : null}
      </Link>
    </Tooltip>
  );

  return (
    <div className="hj-frame">
      <div className="hj-wallpaper" aria-hidden />
      <a href="#main" className="hj-skip">
        Skip to content
      </a>

      {phone ? null : (
        // A landmark around the whole sidebar, so the logo and the account menu are inside one too (UX-013).
        <aside className="hj-sidebar hj-glass" aria-label="Sidebar">
          <div className="hj-sidebar-top">
            <Lockup />
          </div>
          <ScrollArea className="hj-sidebar-scroll" type="hover" scrollbarSize={6}>
            <SidebarNav pendingApprovals={pendingApprovals} />
          </ScrollArea>
          <div className="hj-sidebar-foot">
            <AccountMenu row />
          </div>
        </aside>
      )}

      <header className="hj-toolbar">
        {phone ? (
          <>
            <div className="hj-toolbar-group hj-glass-control" style={{ paddingRight: 12, paddingLeft: tabbar ? 14 : undefined, gap: 4 }}>
              {tabbar ? null : (
                <span className="hj-toolbar-button">
                  <Burger
                    opened={opened}
                    onClick={toggle}
                    size="sm"
                    aria-label={opened ? 'Close menu' : 'Open menu'}
                    aria-expanded={opened}
                  />
                </span>
              )}
              <Lockup height={22} />
            </div>
            <div className="hj-toolbar-group hj-glass-control">
              <button type="button" className="hj-toolbar-button" onClick={openPalette} aria-label="Search pages and people">
                <IconSearch size={19} stroke={1.7} aria-hidden />
              </button>
              {bell}
              <AccountMenu />
            </div>
          </>
        ) : (
          <>
            <div className="hj-toolbar-start" />
            <UnstyledButton className="hj-search-trigger hj-glass-control" onClick={openPalette} aria-keyshortcuts="Control+K Meta+K">
              <IconSearch size={17} stroke={1.9} aria-hidden />
              <span>Search pages and people</span>
              <span className="hj-kbd" aria-hidden>
                {SHORTCUT}
              </span>
            </UnstyledButton>
            <div className="hj-toolbar-end">
              <CompanySwitcher compact />
              <div className="hj-toolbar-group hj-glass-control">{bell}</div>
            </div>
          </>
        )}
      </header>

      {phone ? (
        <Drawer
          opened={opened}
          onClose={close}
          size={312}
          padding={0}
          title={<Lockup height={22} />}
          styles={{ header: { paddingInline: 18, minHeight: 60 }, body: { padding: 0 } }}
          closeButtonProps={{ 'aria-label': 'Close menu' }}
        >
          <Box px="sm" pb="sm">
            <CompanySwitcher />
          </Box>
          <SidebarNav pendingApprovals={pendingApprovals} />
        </Drawer>
      ) : null}

      <main className="hj-main" id="main" tabIndex={-1}>
        <div className="hj-sheet" ref={sheet}>
          <OfflineBanner />
          <OnboardingBanner />
          {/* A page that fails to render shows a panel here; the menu and toolbar keep working (UX-001). */}
          <ErrorBoundary resetKey={loc.pathname}>
            <Suspense fallback={<PageLoader />}>
              <div className="hj-page" ref={page}>
                <Outlet />
              </div>
              <PopupNotices onBusyChange={setNoticesOpen} />
            </Suspense>
          </ErrorBoundary>
        </div>
      </main>

      {tabbar ? <TabBar tabs={tabs} menuOpen={opened} onMenu={toggle} waiting={pendingApprovals} /> : null}

      <CommandPalette />
      <SessionTimeout />
      <Tour phone={phone} noticesOpen={noticesOpen} />
      <UnsavedChangesPrompt />
    </div>
  );
}
