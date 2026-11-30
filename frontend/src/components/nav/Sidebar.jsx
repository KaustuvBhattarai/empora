import { IconChevronDown, IconChevronRight } from '@tabler/icons-react';
import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { findPage, showsApprovals } from '../../lib/navigation';
import { pickRigoItem, rigoEntryAt, sidebarParts } from '../../lib/rigoNav';
import { useAccess } from '../../lib/useAccess';
import { MenuPanel } from './MenuPanel';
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

/**
 * A folded list is `hidden` and also `display: none` inline: the focus trap of the phone menu drawer (Mantine) only
 * recognises the inline style, and without it counted the links of folded lists as reachable, so Tab left the drawer
 * after its last visible item (UX-012).
 */
const FOLDED = { display: 'none' };
const folded = (isFolded) => (isFolded ? FOLDED : undefined);

/**
 * Scroll the nearest scrolling box (the sidebar, the menu drawer) so `el` is in view. Unlike scrollIntoView it does not
 * move the browser's starting point for Tab, so the first Tab on a page still reaches "Skip to content" (UX-011).
 */
function bringIntoView(el) {
  let box = el.parentElement;
  while (box && box !== document.body) {
    const { overflowY } = window.getComputedStyle(box);
    if (/(auto|scroll)/.test(overflowY) && box.scrollHeight > box.clientHeight) break;
    box = box.parentElement;
  }
  if (!box || box === document.body) return;
  const e = el.getBoundingClientRect();
  const b = box.getBoundingClientRect();
  if (e.top < b.top) box.scrollTop -= b.top - e.top + 8;
  else if (e.bottom > b.bottom) box.scrollTop += e.bottom - b.bottom + 8;
}

function countLabel(n) {
  return n > 99 ? '99+' : String(n);
}

/**
 * The main navigation (audit 03 NAV-1, NAV-8, NAV-9): sections of the menu as collapsible headings, and inside
 * them one row per part of the app with its icon. A part with several pages opens to list them; the part holding the
 * current page is open and marked. Only pages this person can open are listed (lib/navigation), so a link always
 * leads somewhere. Used in the desktop sidebar and in the phone drawer.
 *
 * Top to bottom: the person's own work and the company pages, then the HR menu laid out as RigoHR lays it out
 * (lib/rigoNav: Core HR, Leave & Time, Payroll, … each opening to Overview, Operation and Options with Rigo's groups),
 * then contractor payments and the group of companies, which Rigo does not have.
 */
export function SidebarNav({ pendingApprovals = 0 }) {
  const ctx = useAccess();
  const { pathname, search, hash } = useLocation();
  const { top, rigo, bottom } = useMemo(() => sidebarParts(ctx), [ctx]);
  const atRigo = rigoEntryAt(pathname, `${search}${hash}`);
  const current = atRigo ? null : findPage(pathname);
  const activePath = current ? (current.record ? current.parent.path : current.page.path) : null;
  // On a record (one employee, one pay run) its list is marked as the place you are in, not as the page itself.
  const mark = (path) => (path === activePath ? (current?.record ? 'true' : 'page') : undefined);
  const onRecord = !!findPage(pathname)?.record;
  const activeModule = atRigo ? `rigo:${atRigo.module.id}` : (current?.module.id ?? null);
  const activeSection = atRigo ? 'hr' : (current?.section.id ?? null);
  const [closed, setClosed] = useState(readClosed);
  // One part open at a time: the part opened by hand since the last move (null: closed by hand), otherwise the part
  // holding the current page. Opening another part closes the one that was open.
  const [chosen, setChosen] = useState(undefined);
  const baseId = useId();
  const isOpen = (id) => (chosen === undefined ? id === activeModule : chosen === id);

  // Moving to another part (from the menu, a link or the command palette) opens that part and closes the others.
  useEffect(() => {
    setChosen(undefined);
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
  const toggleModule = (id) => setChosen(isOpen(id) ? null : id);
  // The HR menu is long: after a move, bring the current item into view (Payroll › Annual Tax Calculation sits far down).
  const navRef = useRef(null);
  useEffect(() => {
    const el = navRef.current?.querySelector('[aria-current]');
    if (el) bringIntoView(el);
  }, [pathname, search, hash]);

  const heading = (id, label, listId, expanded) => (
    <button type="button" className="hj-nav-heading" aria-expanded={expanded} aria-controls={listId} onClick={() => toggleSection(id)}>
      <span>{label}</span>
      <IconChevronDown size={14} stroke={1.8} aria-hidden />
    </button>
  );
  const sectionBlock = (s) => {
    const listId = `${baseId}-s-${s.id}`;
    const expanded = !s.label || !closed[s.id];
    return (
      <div className="hj-nav-group" key={s.id}>
        {s.label ? heading(s.id, s.label, listId, expanded) : null}
        <ul id={listId} hidden={!expanded} style={folded(!expanded)}>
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
  };
  const hrListId = `${baseId}-s-hr`;
  const hrExpanded = !closed.hr;

  return (
    <nav aria-label="Main" className="hj-nav" ref={navRef}>
      {top.map(sectionBlock)}
      {rigo.length ? (
        <div className="hj-nav-group">
          {heading('hr', 'HR', hrListId, hrExpanded)}
          <ul id={hrListId} hidden={!hrExpanded} style={folded(!hrExpanded)}>
            {rigo.map((m) => (
              <RigoModule
                key={m.id}
                module={m}
                baseId={baseId}
                active={atRigo}
                onRecord={onRecord}
                open={isOpen(`rigo:${m.id}`)}
                onToggle={() => toggleModule(`rigo:${m.id}`)}
              />
            ))}
          </ul>
        </div>
      ) : null}
      {bottom.map(sectionBlock)}
    </nav>
  );
}

/**
 * One module of the HR menu: Overview is a link; Operation and Options open a panel beside the sidebar with Rigo's
 * groups in columns (MenuPanel), so the sidebar stays three short rows per module. The item you are on is shown under
 * its row, so the sidebar still says where you are.
 */
function RigoModule({ module: m, baseId, active, onRecord, open, onToggle }) {
  const Icon = navIcon(m.icon);
  const within = active?.module.id === m.id;
  const [panel, setPanel] = useState(null);
  const anchors = useRef({});
  const { pathname, search, hash } = useLocation();
  useEffect(() => {
    setPanel(null);
  }, [pathname, search, hash]);
  const subId = `${baseId}-rigo-${m.id}`;
  const mark = (item) => (active?.item.id === item.id ? (onRecord ? 'true' : 'page') : undefined);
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
        <IconChevronRight className="hj-nav-chevron" size={14} stroke={1.8} aria-hidden />
      </button>
      <ul id={subId} className="hj-nav-sub" hidden={!open} style={folded(!open)}>
        {m.areas.map((a) => {
          const only = a.groups.length === 1 && a.groups[0].items.length === 1 ? a.groups[0].items[0] : null;
          if (only)
            return (
              <li key={a.id}>
                <RigoLink item={only} label={a.label} mark={mark} />
              </li>
            );
          const here = within && active.area.id === a.id ? active.item : null;
          return (
            <li key={a.id}>
              <button
                ref={(el) => {
                  anchors.current[a.id] = el;
                }}
                type="button"
                className="hj-nav-area"
                aria-haspopup="dialog"
                aria-expanded={panel === a.id}
                data-within={here ? true : undefined}
                onClick={() => setPanel((p) => (p === a.id ? null : a.id))}
              >
                <span>{a.label}</span>
                <IconChevronRight className="hj-nav-chevron" size={13} stroke={1.8} aria-hidden />
              </button>
              <MenuPanel
                module={m}
                area={a}
                mark={mark}
                opened={panel === a.id}
                onClose={() => setPanel(null)}
                anchor={anchors.current[a.id] ?? null}
              />
              {here ? (
                <div className="hj-nav-here">
                  <RigoLink item={here} label={here.label} mark={mark} />
                </div>
              ) : null}
            </li>
          );
        })}
      </ul>
    </li>
  );
}

function RigoLink({ item, label, mark }) {
  return (
    <Link
      to={item.href}
      className="hj-nav-subitem"
      aria-current={mark(item)}
      title={item.desc || undefined}
      onClick={() => pickRigoItem(item.id)}
    >
      {label}
      {item.planned ? <span className="hj-nav-planned"> planned</span> : null}
    </Link>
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
        <Link to={p.path} className="hj-nav-item" aria-current={mark(p.path)} data-tour={`nav-${m.id}`}>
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
        data-tour={`nav-${m.id}`}
        onClick={onToggle}
      >
        <Icon size={18} stroke={1.6} aria-hidden />
        <span className="hj-nav-item-label">{m.label}</span>
        {badge}
        <IconChevronRight className="hj-nav-chevron" size={14} stroke={1.8} aria-hidden />
      </button>
      <ul id={subId} className="hj-nav-sub" hidden={!open} style={folded(!open)}>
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
