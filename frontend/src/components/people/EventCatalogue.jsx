import { Button, Group, Stack, Switch, Text, Textarea, TextInput } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { people } from '../../api/people';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { DataTable } from '../DataTable';
import { SectionTitle } from '../PageHeader';

const ICON = { size: 16, stroke: 1.6 };

/** One event of the catalogue: its name, whether it shows on the employee's own history, and its reasons. */
function EventSheet({ type, onClose, onChanged }) {
  const reasons = useQuery(() => people.eventReasons({ kind: type.kind, all: 1 }), [type.kind]);
  const [label, setLabel] = useState(type.label);
  const [shown, setShown] = useState(type.showInHistory);
  const [text, setText] = useState('');
  const [csv, setCsv] = useState('');
  const [busy, setBusy] = useState(false);
  const run = async (fn, ok) => {
    setBusy(true);
    try {
      await fn();
      if (ok) toast.ok(ok);
      await reasons.reload();
      onChanged();
    } catch (e) {
      toast.err(e, 'Not saved');
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened onClose={onClose} position="right" size="md" title={type.label}>
      <Stack gap="md">
        <TextInput label="Name" value={label} onChange={(e) => setLabel(e.currentTarget.value)} maxLength={80} />
        <Switch
          label="Show in the employee's history"
          description="When off, the event leaves the employee's own and their manager's timeline. HR still sees it."
          checked={shown}
          onChange={(e) => setShown(e.currentTarget.checked)}
        />
        <Group justify="flex-end">
          <Button
            loading={busy}
            disabled={!label.trim() || (label === type.label && shown === type.showInHistory)}
            onClick={() => run(() => people.updateEventType(type.kind, { label: label.trim(), showInHistory: shown }), 'Saved.')}
          >
            Save
          </Button>
        </Group>

        <SectionTitle hint="Reasons HR can pick when recording this event. A reason that is switched off stays on past events.">
          Reasons
        </SectionTitle>
        {(reasons.data?.reasons ?? []).length ? (
          <Stack gap="xs">
            {reasons.data.reasons.map((r) => (
              <Group key={r.id} justify="space-between" wrap="nowrap">
                <Text size="sm" c={r.active ? undefined : 'dimmed'} style={{ overflowWrap: 'anywhere' }}>
                  {r.text}
                  {r.active ? '' : ' (off)'}
                </Text>
                <Group gap="xs" wrap="nowrap">
                  <Button
                    size="compact-xs"
                    variant="default"
                    onClick={() => run(() => people.updateEventReason(r.id, { active: !r.active }))}
                  >
                    {r.active ? 'Switch off' : 'Switch on'}
                  </Button>
                  <Button size="compact-xs" variant="default" onClick={() => run(() => people.deleteEventReason(r.id), 'Removed.')}>
                    Remove
                  </Button>
                </Group>
              </Group>
            ))}
          </Stack>
        ) : (
          <Text size="sm" c="dimmed">
            No reasons yet. Without reasons, the reason is typed when the event is recorded.
          </Text>
        )}
        <Group gap="xs" align="flex-end" wrap="nowrap">
          <TextInput style={{ flex: 1 }} label="New reason" value={text} maxLength={200} onChange={(e) => setText(e.currentTarget.value)} />
          <Button
            leftSection={<IconPlus {...ICON} />}
            disabled={!text.trim()}
            loading={busy}
            onClick={() =>
              run(async () => {
                await people.createEventReason({ kind: type.kind, text: text.trim() });
                setText('');
              }, 'Reason added.')
            }
          >
            Add
          </Button>
        </Group>

        <SectionTitle hint="Paste a CSV with the columns Event and Event Reason (one row per reason, for every event at once).">
          Load reasons from a file
        </SectionTitle>
        <Textarea
          aria-label="Reasons CSV"
          autosize
          minRows={3}
          maxRows={8}
          placeholder={'Event,Event Reason\nPromotion,Annual promotion'}
          value={csv}
          onChange={(e) => setCsv(e.currentTarget.value)}
        />
        <Group justify="flex-end">
          <Button
            variant="default"
            disabled={!csv.trim()}
            loading={busy}
            onClick={() =>
              run(async () => {
                const r = await people.importEventReasons(csv, false);
                if (r.errors.length) throw new Error(`Row ${r.errors[0].row}: ${r.errors[0].message}. Nothing was loaded.`);
                setCsv('');
                toast.ok(`${r.added} reasons loaded, ${r.skipped} already there.`);
              })
            }
          >
            Load reasons
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

/** Org structure > Events and reasons: Rigo's Events and Event Reasons master. */
export function EventCatalogue() {
  const q = useQuery(() => people.eventTypes(), []);
  const [open, setOpen] = useState(null);
  const types = q.data?.types ?? [];
  return (
    <>
      <SectionTitle hint="The events HR can record, grouped as in Rigo, and the reasons each one offers.">Events and reasons</SectionTitle>
      <DataTable
        rows={types}
        rowKey={(t) => t.kind}
        loading={q.loading && !q.data}
        onRowClick={(t) => setOpen(t)}
        emptyTitle="No events"
        columns={[
          { key: 'category', header: 'Category', nowrap: true, render: (t) => t.categoryLabel },
          { key: 'event', header: 'Event', minWidth: 180, render: (t) => t.label },
          { key: 'reasons', header: 'Reasons', align: 'right', nowrap: true, render: (t) => <span className="num">{t.reasons}</span> },
          { key: 'shown', header: 'Shown in history', nowrap: true, render: (t) => (t.showInHistory ? 'Yes' : 'No') },
        ]}
      />
      {open ? <EventSheet type={open} onClose={() => setOpen(null)} onChanged={() => q.reload()} /> : null}
    </>
  );
}
