import { ActionIcon, Button, Group, Paper, SegmentedControl, Select, Stack, Table, Text, Textarea } from '@mantine/core';
import { IconTrash } from '@tabler/icons-react';
import { useMemo, useState } from 'react';
import { performance as perfApi } from '../../api/performance';
import { useAuth } from '../../auth/AuthProvider';
import { DateField } from '../../components/BsDatePicker';
import { EmptyState } from '../../components/EmptyState';
import { SectionTitle } from '../../components/PageHeader';
import { fiscalLabel, fmtAd, fmtDateShort, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

// Rigo's journal words; Rigo's "negative" is Empora's 'improvement'.
const TAGS = [
  { value: 'neutral', label: 'Neutral' },
  { value: 'positive', label: 'Positive' },
  { value: 'improvement', label: 'Negative' },
];
const tagLabel = (t) => TAGS.find((x) => x.value === t)?.label ?? t;

function ratingOf(r) {
  const v = r.final_rating ?? r.manager_score;
  if (v === null || v === undefined) return '—';
  const n = Number(v);
  const label = Array.isArray(r.rating_labels) ? r.rating_labels[Math.min(5, Math.max(1, Math.round(n))) - 1] : null;
  return `${n.toFixed(n % 1 ? 1 : 0)}${label ? ` · ${label}` : ''}${r.final_rating === null || r.final_rating === undefined ? ' (manager)' : ''}`;
}

/**
 * Rigo's Profile › Performance and Journal (CH-13) on the employee record: the review cycles with their period and
 * rating, and the journal by fiscal year with a note and its tag. HR sees every note; a manager sees their own.
 */
export function EmployeePerformanceTab({ employeeId }) {
  const { user } = useAuth();
  const reviews = useQuery(() => perfApi.employeeReviews(employeeId), [employeeId]);
  const journal = useQuery(() => perfApi.journal(employeeId), [employeeId]);
  const thisYear = fiscalLabel(todayNpt());
  const [year, setYear] = useState(thisYear);
  const [date, setDate] = useState(todayNpt());
  const [tag, setTag] = useState('neutral');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const entries = useMemo(() => journal.data?.entries ?? [], [journal.data]);
  const years = useMemo(
    () => [...new Set([thisYear, ...entries.map((j) => fiscalLabel(j.note_date))].filter(Boolean))].sort().reverse(),
    [entries, thisYear],
  );
  const shown = entries.filter((j) => fiscalLabel(j.note_date) === year);

  const add = async () => {
    setBusy(true);
    try {
      await perfApi.addJournal({ employeeId, noteDate: date, tag, note: note.trim() });
      setNote('');
      setYear(fiscalLabel(date));
      toast.ok('Note saved.');
      await journal.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const remove = async (id) => {
    try {
      await perfApi.deleteJournal(id);
      await journal.reload();
    } catch (e) {
      toast.err(e);
    }
  };

  const rows = reviews.data?.reviews ?? [];
  return (
    <Stack gap="xl">
      <Paper withBorder p="lg">
        <SectionTitle hint="Each review cycle this person was in, with its period and rating.">Performance</SectionTitle>
        {rows.length ? (
          <Table.ScrollContainer minWidth={560} mt="sm">
            <Table>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Review cycle</Table.Th>
                  <Table.Th>Period</Table.Th>
                  <Table.Th>Rating</Table.Th>
                  <Table.Th>State</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {rows.map((r) => (
                  <Table.Tr key={r.id}>
                    <Table.Td>{r.cycle_name}</Table.Td>
                    <Table.Td>
                      {fmtAd(r.period_start)} to {fmtAd(r.period_end)}
                    </Table.Td>
                    <Table.Td>{ratingOf(r)}</Table.Td>
                    <Table.Td>
                      <Text size="sm" c="dimmed">
                        {r.acknowledged_at ? 'Acknowledged' : r.released_at ? 'Released' : r.manager_submitted_at ? 'Rated' : 'In progress'}
                      </Text>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        ) : (
          <EmptyState compact title="No reviews yet" hint="Reviews show here once a cycle that includes this person is launched." />
        )}
      </Paper>

      <Paper withBorder p="lg">
        <SectionTitle
          hint="Dated notes about what happened, so reviews rest on evidence. HR sees every note; a manager sees the notes they wrote."
          actions={<Select size="xs" w={120} aria-label="Year" value={year} onChange={(v) => v && setYear(v)} data={years} />}
        >
          Journal
        </SectionTitle>
        <Stack gap="xs" mt="sm">
          <Group gap="xs" wrap="wrap" align="flex-end">
            <DateField label="Date" value={date} onChange={setDate} maxDate={todayNpt()} w={190} />
            <SegmentedControl size="xs" value={tag} onChange={setTag} data={TAGS} />
          </Group>
          <Textarea
            placeholder="What happened, and what was the impact?"
            autosize
            minRows={2}
            maxLength={4000}
            value={note}
            onChange={(e) => setNote(e.currentTarget.value)}
          />
          <Group justify="flex-end">
            <Button size="sm" onClick={add} loading={busy} disabled={!note.trim() || !date}>
              Add note
            </Button>
          </Group>
        </Stack>
        <Stack gap="xs" mt="md">
          {shown.length ? (
            shown.map((j) => (
              <Paper key={j.id} withBorder radius="md" p="sm">
                <Group justify="space-between" wrap="nowrap">
                  <Text size="xs" c="dimmed">
                    {tagLabel(j.tag)} · {fmtDateShort(j.note_date)} · {j.author_name}
                  </Text>
                  {j.author_id === user?.id ? (
                    <ActionIcon variant="subtle" color="gray" aria-label="Delete note" onClick={() => remove(j.id)}>
                      <IconTrash size={14} />
                    </ActionIcon>
                  ) : null}
                </Group>
                <Text size="sm" mt={4} style={{ whiteSpace: 'pre-wrap' }}>
                  {j.note}
                </Text>
              </Paper>
            ))
          ) : (
            <Text size="sm" c="dimmed">
              No notes in {year}.
            </Text>
          )}
        </Stack>
      </Paper>
    </Stack>
  );
}
