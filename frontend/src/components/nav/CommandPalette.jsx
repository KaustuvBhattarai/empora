import { Loader, Text } from '@mantine/core';
import { useDebouncedValue, useHotkeys } from '@mantine/hooks';
import { Spotlight, spotlight } from '@mantine/spotlight';
import { IconBolt, IconBuildingSkyscraper, IconSearch, IconUser } from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { people as peopleApi } from '../../api/people';
import { useCompanies } from '../../auth/CompaniesProvider';
import { paletteFilter, searchEntries } from '../../lib/navigation';
import { pickRigoItem, rigoSearchEntries } from '../../lib/rigoNav';
import { quickActionsFor } from '../../lib/quickActions';
import { useAccess, useCanOpen } from '../../lib/useAccess';
import { PersonCardModal } from '../people/PersonCardModal';
import { navIcon } from './navIcons';

/** People shown for a search; the directory itself caps a search at 1000. */
const PEOPLE_SHOWN = 8;

/**
 * The command palette (Ctrl/⌘ K, or the search box in the header): quick actions, every page this person can open
 * (found by its name, the words people use for it or its description), people, and switching company (audit 03
 * NAV-6). People come from the people directory, the same permission-checked list everyone in the company already
 * sees (work details only); HR opens the employee record, everyone else the person's card.
 */
export function CommandPalette() {
  const ctx = useAccess();
  const canOpen = useCanOpen();
  const nav = useNavigate();
  const { me, switchTo } = useCompanies();
  const [query, setQuery] = useState('');
  const [needle] = useDebouncedValue(query.trim(), 250);
  const [found, setFound] = useState({ needle: '', people: [] });
  const [searching, setSearching] = useState(false);
  const [person, setPerson] = useState(null);

  useEffect(() => {
    if (needle.length < 2) {
      setFound({ needle: '', people: [] });
      return undefined;
    }
    let alive = true;
    setSearching(true);
    peopleApi
      .directory({ search: needle, limit: PEOPLE_SHOWN })
      .then((r) => {
        if (alive) setFound({ needle, people: (r.people ?? []).slice(0, PEOPLE_SHOWN) });
      })
      .catch(() => {
        if (alive) setFound({ needle, people: [] });
      })
      .finally(() => {
        if (alive) setSearching(false);
      });
    return () => {
      alive = false;
    };
  }, [needle]);

  const actions = useMemo(() => {
    const quick = quickActionsFor(canOpen).map((a) => ({
      id: a.id,
      label: a.label,
      keywords: a.keywords,
      group: 'Quick actions',
      onClick: () => nav(a.path),
      leftSection: <IconBolt size={18} stroke={1.6} aria-hidden />,
    }));
    // The HR menu's items under Rigo's names first (Salary Processing, Daily Attendance), then every page by Empora's.
    const pages = [...rigoSearchEntries(ctx), ...searchEntries(ctx)].map((e) => {
      const Icon = navIcon(e.icon);
      return {
        id: e.id,
        label: e.label,
        description: e.description,
        keywords: e.keywords,
        group: e.group,
        onClick: () => {
          // A Rigo item keeps its own place in the menu on a page it shares with others.
          pickRigoItem(e.id.startsWith('rigo:') ? e.id.slice(5) : null);
          nav(e.path);
        },
        leftSection: <Icon size={18} stroke={1.6} aria-hidden />,
        rightSection:
          e.where && e.where !== e.label ? (
            <Text size="xs" c="dimmed" style={{ whiteSpace: 'nowrap' }}>
              {e.where}
            </Text>
          ) : null,
      };
    });
    const folks = found.people.map((p) => {
      const record = `/employees/${p.id}`;
      return {
        id: `person:${p.id}`,
        label: p.name_en,
        description: [p.designation, p.unit_name, p.branch_name].filter(Boolean).join(' · ') || 'Colleague',
        // The directory matched on name, code, role, department or skill; keep its matches whatever the words were.
        keywords: [found.needle, p.emp_code ?? ''],
        group: 'People',
        onClick: () => (canOpen(record) ? nav(record) : setPerson(p.id)),
        leftSection: <IconUser size={18} stroke={1.6} aria-hidden />,
      };
    });
    const companies = (me?.companies ?? [])
      .filter((c) => !c.active)
      .map((c) => ({
        id: `switch:${c.id}`,
        label: `Switch to ${c.name}`,
        description: `Work in ${c.name} (${c.code}). The app reloads in that company.`,
        keywords: ['company', 'switch', c.code],
        group: 'Switch company',
        onClick: () => void switchTo(c.id).catch(() => undefined),
        leftSection: <IconBuildingSkyscraper size={18} stroke={1.6} aria-hidden />,
      }));
    return [...quick, ...folks, ...pages, ...companies];
  }, [ctx, canOpen, me, nav, switchTo, found]);

  useHotkeys([['mod+K', () => spotlight.open()]]);

  return (
    <>
      <Spotlight
        actions={actions}
        filter={paletteFilter}
        query={query}
        onQueryChange={setQuery}
        nothingFound={searching ? 'Searching…' : 'Nothing matches. Try a name, or a word such as salary, leave or holidays.'}
        highlightQuery
        shortcut={null}
        scrollable
        maxHeight={440}
        // Drawing all ~100 entries made opening take ~120 ms; the list shows what fits and narrows as you type.
        limit={24}
        // A plain dim, not a live blur (recomputed on every frame while the palette animates and while typing).
        overlayProps={{ color: '#000000', backgroundOpacity: 0.4, blur: 0 }}
        searchProps={{
          leftSection: <IconSearch size={18} stroke={1.6} />,
          rightSection: searching ? <Loader size="xs" /> : null,
          placeholder: 'Search pages and people',
          'aria-label': 'Search pages and people',
        }}
      />
      {person ? <PersonCardModal id={person} onClose={() => setPerson(null)} /> : null}
    </>
  );
}

export function openPalette() {
  spotlight.open();
}
