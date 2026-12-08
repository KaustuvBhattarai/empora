import { CloseButton, FocusTrap, Modal, Portal, TextInput } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { IconChevronDown, IconSearch } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { PHONE } from '../../lib/media';
import { pickRigoItem } from '../../lib/rigoNav';
import { useAppearance } from '../AppearanceProvider';
import { groupIcon } from './navIcons';

/** Whether an item matches every word typed, in its name, its group or its other names (not its description). */
function matches(item, group, words) {
  if (!words.length) return true;
  const hay = [item.label, group.label, ...(item.keywords ?? [])].filter(Boolean).join(' ').toLowerCase();
  return words.every((w) => hay.includes(w));
}

/** The items of one card, sorted for scanning: the working pages first (A–Z), then any "planned" ones (A–Z). */
function orderItems(items) {
  const by = (a, b) => a.label.localeCompare(b.label);
  return [...items.filter((it) => !it.planned).sort(by), ...items.filter((it) => it.planned).sort(by)];
}

/** A group id made safe to use as an element id (for aria-controls). */
const domId = (s) => String(s).replace(/[^a-z0-9_-]+/gi, '-');

// Which cards a person has opened, by group id, kept in this browser so the menu stays how they left it. Absent means
// collapsed: cards start closed, so an area opens as a tidy list of its groups rather than every item at once.
const OPEN_STORE = 'hj-menu-open-cards';
function readOpen() {
  try {
    const v = JSON.parse(window.localStorage.getItem(OPEN_STORE) ?? '{}');
    return v && typeof v === 'object' ? v : {};
  } catch {
    return {};
  }
}
function writeOpen(v) {
  try {
    window.localStorage.setItem(OPEN_STORE, JSON.stringify(v));
  } catch {
    /* storage blocked: the choice lasts for this visit only */
  }
}

/**
 * One area of a module of the HR menu (Payroll › Operation, Core HR › Options) as a pane beside the sidebar, the way
 * Rigo opens its Operation and Options menus: Rigo's groups side by side in columns, so seventy items fit on one
 * screen instead of a long list in the sidebar. The pane sits at a fixed place (level with the top of the sidebar), so
 * it does not move while you filter. A filter narrows the items as you type; Enter opens the first item whose name
 * matches. Esc, a click outside or choosing an item closes it. On a phone it fills the screen.
 */
export function MenuPanel({ module: m, area, mark, opened, onClose, anchor }) {
  const phone = useMediaQuery(PHONE);
  const { prefs } = useAppearance();
  const navigate = useNavigate();
  const [q, setQ] = useState('');
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  // "Planned" items (features Empora has not built yet) are hidden unless the person turned them on in Appearance.
  const showPlanned = prefs.showPlanned;
  const groups = area.groups
    .map((g) => ({ ...g, items: g.items.filter((it) => (showPlanned || !it.planned) && matches(it, g, words)) }))
    .filter((g) => g.items.length);
  const all = groups.flatMap((g) => orderItems(g.items));
  const first = all.find((it) => words.every((w) => it.label.toLowerCase().includes(w))) ?? all[0];
  // One card per group when there are several; a single group shows as a plain, column-flowing list (the title names it).
  const asCards = groups.length > 1;
  const title = `${m.label} · ${area.label}`;

  // Collapsible cards (so HR is not faced with every item at once): each card remembers whether it is open. While
  // filtering, every matching card is forced open so a result is never hidden behind a collapsed card.
  const [open, setOpen] = useState(readOpen);
  const searching = words.length > 0;
  const cardIds = asCards ? groups.map((g) => g.id) : [];
  const allOpen = cardIds.length > 0 && cardIds.every((id) => open[id]);
  const saveOpen = (next) => {
    setOpen(next);
    writeOpen(next);
  };
  const toggleCard = (id) => {
    const next = { ...open };
    if (next[id]) delete next[id];
    else next[id] = true;
    saveOpen(next);
  };
  const toggleAll = () => {
    const next = { ...open };
    if (allOpen) for (const id of cardIds) delete next[id];
    else for (const id of cardIds) next[id] = true;
    saveOpen(next);
  };

  const close = () => {
    setQ('');
    onClose();
  };

  /** The sorted links of one group, as <li> rows: choosing one remembers it (so the sidebar follows) and closes. */
  const renderLinks = (items) =>
    orderItems(items).map((it) => (
      <li key={it.id}>
        <Link
          to={it.href}
          aria-current={mark(it)}
          title={it.desc || undefined}
          onClick={() => {
            pickRigoItem(it.id);
            close();
          }}
        >
          {it.label}
          {it.planned ? <span className="hj-nav-planned"> planned</span> : null}
        </Link>
      </li>
    ));

  // A centered overlay behaves like a dialog: hold the page still behind it while it is open (the phone uses a Modal,
  // which locks scrolling itself).
  useEffect(() => {
    if (!opened || phone) return undefined;
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = prev;
    };
  }, [opened, phone]);

  // Esc closes it; a click on the dark backdrop is handled on the overlay itself (so the click never falls through to
  // the page beneath and triggers something there).
  useEffect(() => {
    if (!opened || phone) return undefined;
    const onKey = (e) => {
      if (e.key === 'Escape') {
        close();
        anchor?.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened, phone]);

  const body = (
    <div className="hj-menu-panel">
      <div className="hj-menu-panel-head">
        <div className="hj-menu-panel-title">{title}</div>
        <TextInput
          data-autofocus
          size="sm"
          radius="md"
          aria-label={`Filter ${title}`}
          placeholder="Filter"
          leftSection={<IconSearch size={15} stroke={1.7} aria-hidden />}
          value={q}
          onChange={(e) => setQ(e.currentTarget.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && first) {
              e.preventDefault();
              close();
              pickRigoItem(first.id);
              navigate(first.href);
            }
          }}
          className="hj-menu-panel-filter"
        />
        {asCards && !searching ? (
          <button type="button" className="hj-menu-expand-all" onClick={toggleAll}>
            {allOpen ? 'Collapse all' : 'Expand all'}
          </button>
        ) : null}
        <CloseButton aria-label="Close" onClick={close} />
      </div>
      <div className="hj-menu-panel-body">
        {groups.length ? (
          asCards ? (
            <div className="hj-menu-cards">
              {groups.map((g) => {
                const Icon = groupIcon(g.label ?? area.label);
                // Open while filtering, when it holds the page you are on, or when you opened it by hand.
                const here = g.items.some((it) => mark(it));
                const isOpen = searching || here || !!open[g.id];
                const listId = `${domId(g.id)}-items`;
                return (
                  <section key={g.id} className="hj-menu-card" data-open={isOpen || undefined} aria-label={g.label ?? area.label}>
                    <button
                      type="button"
                      className="hj-menu-card-head"
                      aria-expanded={isOpen}
                      aria-controls={listId}
                      onClick={() => {
                        if (!searching) toggleCard(g.id);
                      }}
                    >
                      <span className="hj-menu-card-icon">
                        <Icon size={16} stroke={1.7} aria-hidden />
                      </span>
                      <h3>{g.label ?? area.label}</h3>
                      <span className="hj-menu-card-count" aria-hidden>
                        {g.items.length}
                      </span>
                      <IconChevronDown className="hj-menu-card-chevron" size={15} stroke={1.9} aria-hidden />
                    </button>
                    <ul id={listId} hidden={!isOpen}>
                      {renderLinks(g.items)}
                    </ul>
                  </section>
                );
              })}
            </div>
          ) : (
            <ul className="hj-menu-flat">{renderLinks(groups[0].items)}</ul>
          )
        ) : words.length ? (
          <p className="hj-menu-panel-empty">Nothing in {title} matches “{q.trim()}”.</p>
        ) : (
          <p className="hj-menu-panel-empty">
            Everything in {area.label} is planned. Turn on “Show planned” in Appearance to preview what is coming.
          </p>
        )}
      </div>
    </div>
  );

  if (phone)
    return (
      <Modal
        opened={opened}
        onClose={close}
        fullScreen
        withCloseButton={false}
        padding={0}
        title={title}
        styles={{ header: { display: 'none' } }}
      >
        {body}
      </Modal>
    );
  if (!opened) return null;
  return (
    <Portal>
      <div
        className="hj-menu-overlay"
        onClick={(e) => {
          if (e.target === e.currentTarget) close();
        }}
      >
        <FocusTrap active>
          <div className="hj-menu-pane" role="dialog" aria-modal="true" aria-label={title}>
            {body}
          </div>
        </FocusTrap>
      </div>
    </Portal>
  );
}
