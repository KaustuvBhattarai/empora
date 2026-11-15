import { Text } from '@mantine/core';
import { useHotkeys } from '@mantine/hooks';
import { Spotlight, spotlight } from '@mantine/spotlight';
import { IconBuildingSkyscraper, IconSearch } from '@tabler/icons-react';
import { useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { useCompanies } from '../../auth/CompaniesProvider';
import { paletteFilter, searchEntries } from '../../lib/navigation';
import { useAccess } from '../../lib/useAccess';
import { navIcon } from './navIcons';

/**
 * The command palette (Ctrl/⌘ K, or the search box in the header): every page this person can open, found by its
 * name, the words people use for it ("salary", "add employee") or its description, plus switching company
 * (audit 03 NAV-6). It lists exactly the pages the menu would show.
 */
export function CommandPalette() {
  const ctx = useAccess();
  const nav = useNavigate();
  const { me, switchTo } = useCompanies();
  const actions = useMemo(() => {
    const pages = searchEntries(ctx).map((e) => {
      const Icon = navIcon(e.icon);
      return {
        id: e.id,
        label: e.label,
        description: e.description,
        keywords: e.keywords,
        group: e.group,
        onClick: () => nav(e.path),
        leftSection: <Icon size={18} stroke={1.6} aria-hidden />,
        rightSection:
          e.where && e.where !== e.label ? (
            <Text size="xs" c="dimmed" style={{ whiteSpace: 'nowrap' }}>
              {e.where}
            </Text>
          ) : null,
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
    return [...pages, ...companies];
  }, [ctx, me, nav, switchTo]);

  useHotkeys([['mod+K', () => spotlight.open()]]);

  return (
    <Spotlight
      actions={actions}
      filter={paletteFilter}
      nothingFound="No page matches. Try another word, such as salary, leave or holidays."
      highlightQuery
      shortcut={null}
      scrollable
      maxHeight={440}
      searchProps={{
        leftSection: <IconSearch size={18} stroke={1.6} />,
        placeholder: 'Search pages',
        'aria-label': 'Search pages',
      }}
    />
  );
}

export function openPalette() {
  spotlight.open();
}
