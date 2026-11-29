import { CloseButton, FocusTrap, Modal, Portal, TextInput } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { IconSearch } from '@tabler/icons-react';
import { useEffect, useLayoutEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { PHONE } from '../../lib/media';
import { pickRigoItem } from '../../lib/rigoNav';

/** Whether an item matches every word typed, in its name, its group or its other names (not its description). */
function matches(item, group, words) {
  if (!words.length) return true;
  const hay = [item.label, group.label, ...(item.keywords ?? [])].filter(Boolean).join(' ').toLowerCase();
  return words.every((w) => hay.includes(w));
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
  const navigate = useNavigate();
  const [q, setQ] = useState('');
  const [left, setLeft] = useState(0);
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const groups = area.groups.map((g) => ({ ...g, items: g.items.filter((it) => matches(it, g, words)) })).filter((g) => g.items.length);
  const all = groups.flatMap((g) => g.items);
  const first = all.find((it) => words.every((w) => it.label.toLowerCase().includes(w))) ?? all[0];
  const title = `${m.label} · ${area.label}`;
  const close = () => {
    setQ('');
    onClose();
  };

  // Beside the sidebar: its right edge (the card that holds the menu), measured when the pane opens.
  useLayoutEffect(() => {
    if (!opened || phone) return;
    const card = anchor?.closest('.hj-sidebar') ?? anchor?.closest('nav');
    setLeft(card ? card.getBoundingClientRect().right : 288);
  }, [opened, phone, anchor]);

  // Esc and a click outside (the button that opened it toggles it itself).
  useEffect(() => {
    if (!opened || phone) return undefined;
    const onKey = (e) => {
      if (e.key === 'Escape') {
        close();
        anchor?.focus();
      }
    };
    const onDown = (e) => {
      // By class, not a ref: the focus trap puts its own ref on the pane.
      if (e.target.closest?.('.hj-menu-pane') || anchor?.contains(e.target)) return;
      close();
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('pointerdown', onDown);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('pointerdown', onDown);
    };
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
        <CloseButton aria-label="Close" onClick={close} />
      </div>
      <div className="hj-menu-panel-body">
        {groups.length ? (
          <div className="hj-menu-panel-cols">
            {groups.map((g) => (
              <section key={g.id} className="hj-menu-panel-group" aria-label={g.label ?? area.label}>
                {g.label && area.groups.length > 1 ? <h3>{g.label}</h3> : null}
                <ul>
                  {g.items.map((it) => (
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
                  ))}
                </ul>
              </section>
            ))}
          </div>
        ) : (
          <p className="hj-menu-panel-empty">
            Nothing in {title} matches “{q.trim()}”.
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
      <FocusTrap active>
        <div className="hj-menu-pane" role="dialog" aria-label={title} style={{ left: left + 12 }}>
          {body}
        </div>
      </FocusTrap>
    </Portal>
  );
}
