import { Alert, Badge, Center, Group, Loader, ScrollArea, Text, TextInput, UnstyledButton } from '@mantine/core';
import { IconFilePlus, IconSearch } from '@tabler/icons-react';
import { useMemo, useState } from 'react';

/** Who a sample is written for. */
export const RECIPIENT_TAG = {
  employee: { label: 'For an employee', color: 'blue' },
  external: { label: 'For an outside party', color: 'grape' },
};

/**
 * The gallery of samples to start from: a search box on top, categories on the left (with counts), compact cards on
 * the right, and "Blank document". `onPick(sample | null)`: null starts a blank page.
 */
export function SamplePicker({ data, loading, error, onPick, busyId }) {
  const [cat, setCat] = useState('all');
  const [q, setQ] = useState('');
  const samples = useMemo(() => data?.samples ?? [], [data]);
  const counts = useMemo(() => {
    const c = {};
    for (const s of samples) c[s.category] = (c[s.category] ?? 0) + 1;
    return c;
  }, [samples]);
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const shown = samples.filter(
    (s) =>
      (cat === 'all' || s.category === cat || words.length) &&
      words.every((w) => `${s.title} ${s.description ?? ''}`.toLowerCase().includes(w)),
  );
  const catLabel = Object.fromEntries((data?.categories ?? []).map((c) => [c.id, c.label]));

  if (error) return <Alert color="red">{error}</Alert>;
  return (
    <div className="hj-sp">
      <TextInput
        size="sm"
        className="hj-sp-search"
        placeholder="Search samples"
        aria-label="Search samples"
        leftSection={<IconSearch size={16} stroke={1.6} />}
        value={q}
        onChange={(e) => setQ(e.currentTarget.value)}
      />
      <nav className="hj-sp-nav" aria-label="Sample categories">
        {[{ id: 'all', label: 'All samples' }, ...(data?.categories ?? [])].map((c) => (
          <UnstyledButton
            key={c.id}
            className="hj-sp-cat"
            data-active={cat === c.id && !words.length ? true : undefined}
            aria-current={cat === c.id ? 'true' : undefined}
            onClick={() => {
              setCat(c.id);
              setQ('');
            }}
          >
            <span className="hj-sp-cat-name">{c.label}</span>
            <Text span size="xs" c="dimmed">
              {c.id === 'all' ? samples.length : (counts[c.id] ?? 0)}
            </Text>
          </UnstyledButton>
        ))}
      </nav>
      <ScrollArea className="hj-sp-list" type="auto">
        {loading ? (
          <Center py="xl">
            <Loader size="sm" />
          </Center>
        ) : (
          <div className="hj-sp-grid">
            {!words.length && cat === 'all' ? (
              <UnstyledButton className="hj-sp-card hj-sp-blank" onClick={() => onPick(null)} disabled={!!busyId}>
                <Group gap={6} wrap="nowrap">
                  <IconFilePlus size={18} stroke={1.6} />
                  <Text fw={600} size="sm">
                    Blank document
                  </Text>
                </Group>
                <Text size="xs" c="dimmed" truncate>
                  An empty page with your letterhead.
                </Text>
              </UnstyledButton>
            ) : null}
            {shown.map((s) => (
              <UnstyledButton key={s.id} className="hj-sp-card" onClick={() => onPick(s)} disabled={!!busyId} title={s.description || s.title}>
                <Group justify="space-between" gap={6} wrap="nowrap">
                  <Text fw={600} size="sm" truncate>
                    {s.title}
                  </Text>
                  {busyId === s.id ? <Loader size={14} /> : null}
                </Group>
                <Text size="xs" c="dimmed" truncate>
                  {s.description}
                </Text>
                <Group gap={6} wrap="nowrap" className="hj-sp-meta">
                  {RECIPIENT_TAG[s.recipient] ? (
                    <Badge size="xs" variant="light" color={RECIPIENT_TAG[s.recipient].color}>
                      {RECIPIENT_TAG[s.recipient].label}
                    </Badge>
                  ) : null}
                  {cat === 'all' || words.length ? (
                    <Text size="xs" c="dimmed" truncate>
                      {catLabel[s.category]}
                    </Text>
                  ) : null}
                </Group>
              </UnstyledButton>
            ))}
            {!shown.length ? (
              <Text size="sm" c="dimmed" p="md">
                No sample matches that search.
              </Text>
            ) : null}
          </div>
        )}
      </ScrollArea>
    </div>
  );
}
