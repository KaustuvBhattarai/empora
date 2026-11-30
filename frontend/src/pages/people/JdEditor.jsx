import { Accordion, Button, Group, Paper, Stack, Text, Textarea } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { Drawer } from '@/components/Panel';
import { people } from '../../api/people';
import { DateField } from '../../components/BsDatePicker';
import { EmptyState } from '../../components/EmptyState';
import { SectionTitle } from '../../components/PageHeader';
import { fmtAd, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const Body = ({ children }) => (
  <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
    {children}
  </Text>
);

/**
 * Rigo's Job Description for a designation (CH-19): the current JD, drafts of the next version, and old JDs.
 * Publishing a draft makes it current and keeps the previous one under Old JDs.
 */
export function JdEditor({ designation, onClose }) {
  const id = designation?.id;
  const q = useQuery(() => (id ? people.jds(id) : Promise.resolve(null)), [id]);
  const [texts, setTexts] = useState({});
  const [publishOn, setPublishOn] = useState(todayNpt());
  const [busy, setBusy] = useState(false);
  const d = q.data;

  const act = async (fn, ok) => {
    setBusy(true);
    try {
      await fn();
      if (ok) toast.ok(ok);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const newVersion = () =>
    act(() => people.createJd(id, { body: d?.current?.body || 'Purpose of the role:\n\nKey duties:\n' }), 'Draft added.');
  const textOf = (j) => texts[j.id] ?? j.body;

  return (
    <Drawer opened={!!designation} onClose={onClose} title={`Job description: ${designation?.name_en ?? ''}`} size="lg">
      <Stack gap="lg">
        <Paper withBorder p="md">
          <SectionTitle
            hint={d?.current ? `Version ${d.current.version}, published ${fmtAd(d.current.publishedOn)}` : 'Nothing published yet.'}
            actions={
              d && !d.drafts.length ? (
                <Button size="xs" variant="default" leftSection={<IconPlus size={14} stroke={1.6} />} loading={busy} onClick={newVersion}>
                  New version
                </Button>
              ) : null
            }
          >
            Current JD
          </SectionTitle>
          {d?.current ? <Body>{d.current.body}</Body> : <EmptyState compact title="No job description" hint="Write one and publish it." />}
        </Paper>

        {(d?.drafts ?? []).map((j) => (
          <Paper key={j.id} withBorder p="md">
            <SectionTitle hint="Not seen by anyone until it is published.">{`Draft, version ${j.version}`}</SectionTitle>
            <Textarea
              mt="xs"
              autosize
              minRows={8}
              maxRows={24}
              maxLength={20000}
              value={textOf(j)}
              onChange={(e) => setTexts({ ...texts, [j.id]: e.currentTarget.value })}
            />
            <Group justify="space-between" mt="sm" wrap="wrap" align="flex-end">
              <DateField label="Publish on" value={publishOn} onChange={setPublishOn} maxDate={todayNpt()} w={190} />
              <Group gap="xs">
                <Button variant="subtle" color="red" disabled={busy} onClick={() => act(() => people.deleteJd(id, j.id), 'Draft deleted.')}>
                  Delete draft
                </Button>
                <Button
                  variant="default"
                  disabled={busy || !textOf(j).trim() || textOf(j) === j.body}
                  onClick={() => act(() => people.updateJd(id, j.id, { body: textOf(j) }), 'Draft saved.')}
                >
                  Save draft
                </Button>
                <Button
                  disabled={busy || !textOf(j).trim()}
                  onClick={() =>
                    act(async () => {
                      if (textOf(j) !== j.body) await people.updateJd(id, j.id, { body: textOf(j) });
                      await people.publishJd(id, j.id, publishOn ? { publishedOn: publishOn } : {});
                    }, 'Job description published. The previous one is kept under Old JDs.')
                  }
                >
                  Publish
                </Button>
              </Group>
            </Group>
          </Paper>
        ))}

        <div>
          <SectionTitle hint="Earlier published versions, newest first.">Old JDs</SectionTitle>
          {d?.old?.length ? (
            <Accordion variant="separated" mt="xs">
              {d.old.map((j) => (
                <Accordion.Item key={j.id} value={j.id}>
                  <Accordion.Control>{`Version ${j.version}, published ${fmtAd(j.publishedOn)}`}</Accordion.Control>
                  <Accordion.Panel>
                    <Body>{j.body}</Body>
                  </Accordion.Panel>
                </Accordion.Item>
              ))}
            </Accordion>
          ) : (
            <Text size="sm" c="dimmed">
              None yet.
            </Text>
          )}
        </div>
      </Stack>
    </Drawer>
  );
}
