import { IconMenu2 } from '@tabler/icons-react';
import { useMemo } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { canOpen } from '../../lib/navigation';
import { useAccess } from '../../lib/useAccess';
import { NAV_ICONS } from './navIcons';

/** The everyday pages, in the order of the menu's "Me" section. `tour`: what the first-run tour calls the tab. */
const TABS = [
  { path: '/', label: 'Home', icon: 'home', tour: 'home' },
  { path: '/me/attendance', label: 'Attendance', icon: 'myAttendance', tour: 'attendance' },
  { path: '/me/leave', label: 'Time off', icon: 'timeOff', tour: 'time-off' },
  { path: '/me/payslips', label: 'Pay', icon: 'payslips', tour: 'pay' },
];

/**
 * The tabs this person can open, by the same rule as the menu. None for someone without pages of their own (an
 * account with no employee record): they keep the menu button in the toolbar instead.
 */
export function useTabs() {
  const ctx = useAccess();
  return useMemo(() => {
    const open = TABS.filter((t) => canOpen(t.path, ctx));
    return open.length >= 2 ? open : [];
  }, [ctx]);
}

const isCurrent = (tab, pathname) => (tab.path === '/' ? pathname === '/' : pathname === tab.path || pathname.startsWith(`${tab.path}/`));

/**
 * Phones: the everyday pages in a floating glass bar within reach of a thumb, and the whole menu behind its last
 * button (docs/design-system.md, "The frame"). The count of requests waiting for the person's decision rides on the
 * menu button, as it does on Approvals inside the menu.
 */
export function TabBar({ tabs, menuOpen, onMenu, waiting = 0 }) {
  const { pathname } = useLocation();
  return (
    <nav className="hj-tabbar hj-glass-control" aria-label="Tab bar">
      {tabs.map((t) => {
        const Icon = NAV_ICONS[t.icon];
        const on = isCurrent(t, pathname);
        return (
          <Link key={t.path} to={t.path} className="hj-tab" aria-current={on ? 'page' : undefined} data-tour={`tab-${t.tour}`}>
            <Icon size={23} stroke={on ? 2 : 1.7} aria-hidden />
            <span className="hj-tab-label">{t.label}</span>
          </Link>
        );
      })}
      <button type="button" className="hj-tab" onClick={onMenu} aria-expanded={menuOpen} aria-haspopup="dialog" data-tour="tab-menu">
        <span className="hj-tab-icon">
          <IconMenu2 size={23} stroke={1.7} aria-hidden />
          {waiting > 0 ? (
            <span className="hj-tab-count" aria-hidden>
              {waiting > 99 ? '99+' : waiting}
            </span>
          ) : null}
        </span>
        <span className="hj-tab-label">Menu</span>
        {waiting > 0 ? <span className="hj-visually-hidden">{`, ${waiting} waiting for your decision`}</span> : null}
      </button>
    </nav>
  );
}
