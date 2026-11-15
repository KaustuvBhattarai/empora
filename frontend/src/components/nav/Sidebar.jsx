import { IconChevronDown, IconChevronRight } from '@tabler/icons-react';
import { useEffect, useId, useMemo, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { findPage, showsApprovals, visibleNav } from '../../lib/navigation';
import { useAccess } from '../../lib/useAccess';
import { navIcon } from './navIcons';

const STORE = 'hj-nav-closed-sections';

function readClosed() {
  try {
    const v = JSON.parse(window.localStorage.getItem(STORE) ?? '{}');
    return v && typeof v === 'object' ? v : {};
  } catch {
    return {};
  }
}

function writeClosed(v) {
  try {
    window.localStorage.setItem(STORE, JSON.stringify(v));
  } catch {
    /* storage blocked: the choice lasts for this visit only */
  }
}

function countLabel(n) {
  return n > 99 ? '99+' : String(n);
}

/**
 * The main navigation (audit 03 NAV-1, NAV-8, NAV-9): sections of the menu as collapsible headings, and inside
 * them one row per part of the app with its icon. A part with several pages opens to list them; the part holding the
 * current page is open and marked. Only pages this person can open are listed (lib/navigation), so a link always
 * leads somewhere. Used in the desktop sidebar and in the phone drawer.
 */
export function SidebarNav({ pendingApprovals = 0 }) {
  const ctx = useAccess();
  const { pathname } = useLocation();
  const sections = useMemo(() => visibleNav(ctx), [ctx]);
  const current = findPage(pathname);
  const activePath = current ? (current.record ? current.parent.path : current.page.path) : null;
  // On a record (one employee, one pay run) its list is marked as the place you are in, not as the page itself.
  const mark = (path) => (path === activePath ? (current?.record ? 'true' : 'page') : undefined);
  const activeModule = current?.module.id ?? null;
  const activeSection = current?.section.id ?? null;
  const [closed, setClosed] = useState(readClosed);
  // Parts opened or closed by hand since the last move to another part; otherwise only the current part is open.
  const [toggled, setToggled] = useState({});
  const baseId = useId();
  const isOpen = (id) => toggled[id] ?? id === activeModule;

  // Moving to another part (from the menu, a link or the command palette) tidies the menu: the new part opens and
  // the ones opened by hand to look around close again.
  useEffect(() => {
    setToggled({});
  }, [activeModule]);

  const saveClosed = (next) => {
    setClosed(next);
    writeClosed(next);
  };
  const toggleSection = (id) => {
    const next = { ...closed, [id]: !closed[id] };
    if (!next[id]) delete next[id];
    saveClosed(next);
  };
  // A section folded away opens again when you go to one of its pages, so the current page is always in view.
  useEffect(() => {
    if (!activeSection) return;
    setClosed((c) => {
      if (!c[activeSection]) return c;
      const next = { ...c };
      delete next[activeSection];
      writeClosed(next);
      return next;
    });
  }, [activeSection]);
  const toggleModule = (id) => setToggled((t) => ({ ...t, [id]: !(t[id] ?? id === activeModule) }));

  return (
    <nav aria-label="Main" className="hj-nav">
      {sections.map((s) => {
        const listId = `${baseId}-s-${s.id}`;
        const expanded = !s.label || !closed[s.id];
        return (
          <div className="hj-nav-group" key={s.id}>
            {s.label ? (
              <button
                type="button"
                className="hj-nav-heading"
                aria-expanded={expanded}
                aria-controls={listId}
                onClick={() => toggleSection(s.id)}
              >
                <span>{s.label}</span>
                <IconChevronDown size={14} stroke={1.8} aria-hidden />
              </button>
            ) : null}
            <ul id={listId} hidden={!expanded}>
              {s.modules.map((m) => (
                <ModuleItem
                  key={m.id}
                  module={m}
                  baseId={baseId}
                  mark={mark}
                  within={m.id === activeModule}
                  open={isOpen(m.id)}
                  onToggle={() => toggleModule(m.id)}
                  count={showsApprovals(m) ? pendingApprovals : 0}
                />
              ))}
            </ul>
          </div>
        );
      })}
    </nav>
  );
}

function ModuleItem({ module: m, baseId, mark, within, open, onToggle, count }) {
  const Icon = navIcon(m.icon);
  const badge =
    count > 0 ? (
      <span className="hj-nav-count">
        {countLabel(count)}
        <span className="hj-visually-hidden"> waiting</span>
      </span>
    ) : null;
  if (m.pages.length === 1) {
    const p = m.pages[0];
    return (
      <li>
        <Link to={p.path} className="hj-nav-item" aria-current={mark(p.path)}>
          <Icon size={18} stroke={1.6} aria-hidden />
          <span className="hj-nav-item-label">{m.label}</span>
          {badge}
        </Link>
      </li>
    );
  }
  const subId = `${baseId}-m-${m.id}`;
  return (
    <li>
      <button
        type="button"
        className="hj-nav-item"
        aria-expanded={open}
        aria-controls={subId}
        data-within={within || undefined}
        onClick={onToggle}
      >
        <Icon size={18} stroke={1.6} aria-hidden />
        <span className="hj-nav-item-label">{m.label}</span>
        {badge}
        <IconChevronRight className="hj-nav-chevron" size={14} stroke={1.8} aria-hidden />
      </button>
      <ul id={subId} className="hj-nav-sub" hidden={!open}>
        {m.pages.map((p) => (
          <li key={p.path}>
            <Link to={p.path} className="hj-nav-subitem" aria-current={mark(p.path)}>
              {p.label}
            </Link>
          </li>
        ))}
      </ul>
    </li>
  );
}
