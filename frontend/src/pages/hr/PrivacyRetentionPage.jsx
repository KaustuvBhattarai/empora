import { Alert, Badge, Button, Checkbox, Group, Paper, Stack, Table, Text, Textarea } from '@mantine/core';
import { useState } from 'react';
import { retention as api } from '../../api/privacy';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { ErrorState, LoadingState } from '../../components/feedback';
import { PageHeader } from '../../components/PageHeader';
import { fmtDateShort, fmtNum, relativeTime } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const total = (counts) => Object.values(counts ?? {}).reduce((a, b) => a + b, 0);

function Counts({ counts }) {
  const rows = Object.entries(counts ?? {});
  if (!rows.length)
    return (
      <Text size="sm" c="dimmed">
        None
      </Text>
    );
  return (
    <Stack gap={2}>
      {rows.map(([table, n]) => (
        <Text key={table} size="sm" ff="monospace">
          {table}: {fmtNum(n)}
        </Text>
      ))}
    </Stack>
  );
}

/**
 * Settings → Privacy and retention: what the nightly retention schedule would delete, and HR's sign-off per category.
 * Nothing is deleted in a category until HR signs off a current report for it; Stop deleting switches it back to a
 * dry run.
 */
export default function PrivacyRetentionPage() {
  const q = useQuery(() => api.get(), []);
  const [picked, setPicked] = useState([]);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [stop, setStop] = useState(null);

  if (q.error) return <ErrorState error={q.error} onRetry={q.reload} />;
  if (!q.data) return <LoadingState />;
  const { schedule, enabled, current, signOffs, signOffMaxAgeDays } = q.data;
  const report = current?.report;
  const stale = current && Date.now() - Date.parse(current.generatedAt) > signOffMaxAgeDays * 86_400_000;

  const refresh = async () => {
    setBusy(true);
    try {
      await api.refresh();
      await q.reload();
      toast.ok('The report shows what would be deleted today.', 'Report refreshed');
    } catch (e) {
      toast.err(e, 'Could not refresh the report');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Stack gap="md">
      <PageHeader
        title="Privacy and retention"
        subtitle="Old records are deleted by a nightly schedule, but only in the categories HR has signed off. Until then every night is a dry run: the report below shows what would go."
        actions={
          <Button variant="default" onClick={() => void refresh()} loading={busy}>
            Refresh report
          </Button>
        }
      />

      <Alert color="yellow" variant="light" title="Horizons to confirm">
        The periods below are the recommendations in the implementation plan, not statutes Empora has verified. Confirm them with your legal
        adviser before signing off.
      </Alert>

      <Paper withBorder>
        <Table.ScrollContainer minWidth={760}>
          <Table verticalSpacing="sm" horizontalSpacing="lg">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Category</Table.Th>
                <Table.Th>Kept for</Table.Th>
                <Table.Th>Would delete now</Table.Th>
                <Table.Th>Kept on purpose</Table.Th>
                <Table.Th>Status</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {schedule.map((c) => {
                const r = report?.categories.find((x) => x.key === c.key);
                const on = enabled.includes(c.key);
                return (
                  <Table.Tr key={c.key}>
                    <Table.Td>
                      <Text size="sm" fw={600}>
                        {c.label}
                      </Text>
                      <Text size="xs" c="dimmed" maw={320}>
                        Source: {c.source}
                      </Text>
                    </Table.Td>
                    <Table.Td>
                      <Text size="sm">{c.horizon}</Text>
                      {r ? (
                        <Text size="xs" c="dimmed">
                          Before {fmtDateShort(r.cutoff)}
                        </Text>
                      ) : null}
                    </Table.Td>
                    <Table.Td>{r ? <Counts counts={r.wouldDelete} /> : '—'}</Table.Td>
                    <Table.Td>{r ? <Counts counts={r.kept} /> : '—'}</Table.Td>
                    <Table.Td>
                      {on ? (
                        <Stack gap={4} align="flex-start">
                          <Badge color="red" variant="light">
                            Deleting nightly
                          </Badge>
                          <Button size="compact-xs" variant="subtle" color="gray" onClick={() => setStop(c)}>
                            Stop deleting
                          </Button>
                        </Stack>
                      ) : (
                        <Badge color="gray" variant="light">
                          Dry run
                        </Badge>
                      )}
                    </Table.Td>
                  </Table.Tr>
                );
              })}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Paper>

      <Paper withBorder p="lg">
        <Stack gap="sm">
          <Text fw={600}>Sign off the current report</Text>
          {!current ? (
            <Text size="sm" c="dimmed">
              No report yet. Refresh the report to see what the schedule would delete.
            </Text>
          ) : (
            <>
              <Text size="sm" c="dimmed">
                Report made {relativeTime(current.generatedAt)} (checksum {current.reportSha256.slice(0, 12)}). Signing off a category lets
                the nightly run delete in it from tonight on; each night's deletions are recorded in the audit log.
              </Text>
              {stale ? (
                <Alert color="yellow" variant="light">
                  This report is more than {signOffMaxAgeDays} days old. Refresh it and review the new one before signing off.
                </Alert>
              ) : null}
              <Checkbox.Group value={picked} onChange={setPicked} label="Categories you accept">
                <Group mt="xs">
                  {schedule
                    .filter((c) => !enabled.includes(c.key))
                    .map((c) => {
                      const r = report?.categories.find((x) => x.key === c.key);
                      return <Checkbox key={c.key} value={c.key} label={`${c.label} (${fmtNum(total(r?.wouldDelete))})`} />;
                    })}
                </Group>
              </Checkbox.Group>
              <Textarea
                label="What you checked"
                description="For the record, e.g. the counts against the HR files, and who confirmed the horizon."
                value={note}
                onChange={(e) => setNote(e.currentTarget.value)}
                minRows={2}
                maxLength={1000}
              />
              <Group>
                <Button color="red" disabled={!picked.length || note.trim().length < 10 || stale} onClick={() => setConfirm(true)}>
                  Sign off{picked.length ? ` (${picked.length})` : ''}
                </Button>
              </Group>
            </>
          )}
        </Stack>
      </Paper>

      {signOffs.length ? (
        <Paper withBorder p="lg">
          <Text fw={600} mb="xs">
            Sign-offs
          </Text>
          <Stack gap="xs">
            {signOffs.map((s) => (
              <Text key={s.id} size="sm">
                {fmtDateShort(s.signedOffAt)}: {s.enabledCategories.join(', ')} ({s.note})
              </Text>
            ))}
          </Stack>
        </Paper>
      ) : null}

      <ConfirmDialog
        opened={confirm}
        title="Sign off and enable deletion?"
        confirmLabel="Sign off"
        message={`From tonight, the nightly run deletes the records past their horizon in: ${schedule
          .filter((c) => picked.includes(c.key))
          .map((c) => c.label.toLowerCase())
          .join(', ')}. Deleted records cannot be brought back.`}
        onClose={() => setConfirm(false)}
        onConfirm={async () => {
          try {
            await api.signOff(current.id, picked, note.trim());
            setPicked([]);
            setNote('');
            await q.reload();
            toast.ok('The nightly run deletes in these categories from tonight.', 'Signed off');
          } catch (e) {
            toast.err(e, 'Could not sign off');
          }
        }}
      />
      <ConfirmDialog
        opened={!!stop}
        title="Stop deleting?"
        color="blue"
        confirmLabel="Stop deleting"
        message={`${stop?.label ?? ''} goes back to a dry run. Starting again needs a new sign-off.`}
        onClose={() => setStop(null)}
        onConfirm={async () => {
          try {
            await api.disable([stop.key]);
            await q.reload();
            toast.ok('Back to a dry run.', 'Stopped');
          } catch (e) {
            toast.err(e, 'Could not stop');
          }
        }}
      />
    </Stack>
  );
}
