import { ActionIcon, Badge, Box, Button, Group, Paper, Stack, Text, TextInput, UnstyledButton } from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { IconChevronDown, IconChevronRight, IconSearch } from '@tabler/icons-react';
import { useMemo, useState } from 'react';
import { PersonAvatar } from '../../../components/people/PersonAvatar';
import { nodeTitle } from './OrgNode';

function NodeRow({ id, tree, depth, expanded, toggle, highlight, onOpen }) {
  const node = tree.byId.get(id);
  const kids = tree.children.get(id) ?? [];
  const open = expanded.has(id);
  const hit = highlight.has(id);
  return (
    <Box role="treeitem" aria-level={depth + 1} aria-expanded={kids.length ? open : undefined}>
      <Group
        gap={6}
        wrap="nowrap"
        py={4}
        pl={depth ? 12 : 0}
        style={{ borderRadius: 8, background: hit ? 'var(--hj-selected)' : undefined }}
      >
        {kids.length ? (
          <ActionIcon
            variant="subtle"
            color="gray"
            size="sm"
            onClick={() => toggle(id)}
            aria-label={open ? `Collapse ${node.name_en}` : `Expand ${node.name_en}`}
          >
            {open ? <IconChevronDown size={16} stroke={1.6} /> : <IconChevronRight size={16} stroke={1.6} />}
          </ActionIcon>
        ) : (
          <Box w={22} />
        )}
        <UnstyledButton onClick={() => onOpen(id)} style={{ flex: 1, minWidth: 0 }}>
          <Group gap="sm" wrap="nowrap">
            <PersonAvatar id={id} name={node.name_en} hasAvatar={node.has_avatar} size={32} />
            <div style={{ minWidth: 0 }}>
              <Text size="sm" fw={hit ? 700 : 600} style={{ overflowWrap: 'anywhere' }}>
                {node.name_en}
              </Text>
              <Text size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
                {[nodeTitle(node), node.unit_name].filter(Boolean).join(', ') || '—'}
              </Text>
            </div>
            {kids.length ? (
              <Badge variant="light" color="gray" size="sm" ml="auto" style={{ flexShrink: 0 }}>
                {tree.size.get(id)} {tree.size.get(id) === 1 ? 'report' : 'in team'}
              </Badge>
            ) : null}
          </Group>
        </UnstyledButton>
      </Group>
      {open && kids.length ? (
        <Box role="group" style={{ borderLeft: '1px solid var(--hj-line)', marginLeft: 10 }}>
          {kids.map((k) => (
            <NodeRow
              key={k}
              id={k}
              tree={tree}
              depth={depth + 1}
              expanded={expanded}
              toggle={toggle}
              highlight={highlight}
              onOpen={onOpen}
            />
          ))}
        </Box>
      ) : null}
    </Box>
  );
}

/**
 * The org chart as an indented list: the accessible alternative to the node view, and the lighter one on a phone.
 * `switcher`: the Chart/List control, shown above the list.
 */
export function OrgList({ tree, onOpen, switcher }) {
  const [expanded, setExpanded] = useState(null);
  const [search, setSearch] = useState('');
  const [debounced] = useDebouncedValue(search, 200);

  // Start with the top level open.
  const defaults = useMemo(() => new Set(tree.roots.filter((r) => tree.children.has(r))), [tree]);
  const highlight = useMemo(() => {
    const s = debounced.trim().toLowerCase();
    if (!s) return new Set();
    return new Set(
      [...tree.byId.values()]
        .filter((n) => (n.name_en ?? '').toLowerCase().includes(s) || (n.designation ?? '').toLowerCase().includes(s))
        .map((n) => n.id),
    );
  }, [debounced, tree]);
  // A search opens the path down to every match.
  const shown = useMemo(() => {
    const base = new Set(expanded ?? defaults);
    for (const id of highlight) {
      let p = tree.parent.get(id);
      while (p) {
        base.add(p);
        p = tree.parent.get(p);
      }
    }
    return base;
  }, [expanded, defaults, highlight, tree]);
  const toggle = (id) =>
    setExpanded(() => {
      const n = new Set(shown);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  return (
    <Stack gap="md">
      <Group justify="space-between" wrap="wrap" gap="sm">
        <TextInput
          placeholder="Find someone by name or role"
          leftSection={<IconSearch size={16} stroke={1.6} />}
          value={search}
          onChange={(e) => setSearch(e.currentTarget.value)}
          style={{ flex: '1 1 260px' }}
          maw={420}
          aria-label="Find someone"
        />
        <Group gap="xs" wrap="wrap">
          <Button variant="default" size="xs" onClick={() => setExpanded(new Set([...tree.children.keys()]))}>
            Expand all
          </Button>
          <Button variant="default" size="xs" onClick={() => setExpanded(new Set())}>
            Collapse all
          </Button>
          {switcher}
        </Group>
      </Group>
      <Paper withBorder p="sm" role="tree" aria-label="Org chart">
        {debounced.trim() && !highlight.size ? (
          <Text size="sm" c="dimmed" p="xs">
            Nobody matches “{debounced.trim()}”.
          </Text>
        ) : null}
        {tree.roots.map((r) => (
          <NodeRow key={r} id={r} tree={tree} depth={0} expanded={shown} toggle={toggle} highlight={highlight} onOpen={onOpen} />
        ))}
      </Paper>
    </Stack>
  );
}
