import { ActionIcon, Button, Group, Paper, SegmentedControl, Select, Stack, Text, TextInput, Textarea } from '@mantine/core';
import { IconPlus, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';
import { Drawer } from '@/components/Panel';
import { documents as docsApi } from '../../api/documents';
import { DataTable } from '../../components/DataTable';
import { toast } from '../../lib/toast';

const ICON = { size: 16, stroke: 1.6 };
const TABS = [
  { value: 'categories', label: 'Categories' },
  { value: 'access-groups', label: 'Access groups' },
  { value: 'ack-templates', label: 'Acknowledgement templates' },
];
const LIST_KEY = { categories: 'categories', 'access-groups': 'accessGroups', 'ack-templates': 'ackTemplates' };
const blank = (kind) =>
  kind === 'access-groups'
    ? { name: '', rules: [{ level: '', orgUnitId: null, designation: '' }] }
    : kind === 'ack-templates'
      ? { name: '', body: 'I have read and understood this document and will follow it.' }
      : { name: '' };

/** Rigo's Organization resources lists: categories, access groups (levels paired with departments or job titles) and
 *  acknowledgement templates. `lists` is the resourceLists() query; `units` the departments. */
export function ResourceListsDrawer({ opened, onClose, lists, units }) {
  const [tab, setTab] = useState('categories');
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const rows = lists.data?.[LIST_KEY[tab]] ?? [];
  const unitName = (id) => (units ?? []).find((u) => u.id === id)?.name_en ?? '';
  const save = async () => {
    setBusy(true);
    try {
      const body =
        tab === 'access-groups'
          ? {
              name: form.name.trim(),
              rules: form.rules
                .map((r) => ({
                  level: r.level?.trim() || null,
                  orgUnitId: r.orgUnitId || null,
                  designation: r.designation?.trim() || null,
                }))
                .filter((r) => r.level || r.orgUnitId || r.designation),
            }
          : tab === 'ack-templates'
            ? { name: form.name.trim(), body: form.body.trim() }
            : { name: form.name.trim() };
      if (form.id) await docsApi.updateResourceItem(tab, form.id, body);
      else await docsApi.addResourceItem(tab, body);
      toast.ok('Saved.');
      setForm(null);
      await lists.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const remove = async (r) => {
    try {
      await docsApi.deleteResourceItem(tab, r.id);
      toast.ok('Removed.');
      await lists.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const describe = (r) =>
    tab === 'access-groups'
      ? (r.rules ?? []).map((x) => [x.level, unitName(x.orgUnitId), x.designation].filter(Boolean).join(' in ')).join('; ') +
        ` (${r.members} ${r.members === 1 ? 'person' : 'people'})`
      : tab === 'ack-templates'
        ? r.body
        : '';
  return (
    <Drawer opened={opened} onClose={onClose} position="right" size="lg" title={<Text fw={600}>Resource lists</Text>}>
      <Stack gap="md">
        <SegmentedControl
          value={tab}
          onChange={(v) => {
            setTab(v);
            setForm(null);
          }}
          data={TABS}
          fullWidth
        />
        {form ? (
          <Paper withBorder p="md">
            <Stack gap="sm">
              <TextInput
                label="Name"
                required
                maxLength={80}
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.currentTarget.value })}
              />
              {tab === 'ack-templates' ? (
                <Textarea
                  label="Statement the employee acknowledges"
                  autosize
                  minRows={2}
                  maxLength={4000}
                  value={form.body}
                  onChange={(e) => setForm({ ...form, body: e.currentTarget.value })}
                />
              ) : null}
              {tab === 'access-groups' ? (
                <Stack gap="xs">
                  <Text size="sm" fw={500}>
                    Who is in it
                  </Text>
                  <Text size="xs" c="dimmed">
                    Each line pairs a level with a department or a job title; leave a part empty to match any.
                  </Text>
                  {form.rules.map((r, i) => (
                    <Group key={i} gap="xs" wrap="nowrap" align="flex-end">
                      <TextInput
                        aria-label="Level"
                        placeholder="Level"
                        value={r.level ?? ''}
                        onChange={(e) =>
                          setForm({ ...form, rules: form.rules.map((x, j) => (j === i ? { ...x, level: e.currentTarget.value } : x)) })
                        }
                        w={130}
                      />
                      <Select
                        aria-label="Department"
                        placeholder="Any department"
                        clearable
                        searchable
                        value={r.orgUnitId ?? null}
                        data={(units ?? []).map((u) => ({ value: u.id, label: u.name_en }))}
                        onChange={(v) => setForm({ ...form, rules: form.rules.map((x, j) => (j === i ? { ...x, orgUnitId: v } : x)) })}
                        w={180}
                      />
                      <TextInput
                        aria-label="Job title"
                        placeholder="Job title"
                        value={r.designation ?? ''}
                        onChange={(e) =>
                          setForm({
                            ...form,
                            rules: form.rules.map((x, j) => (j === i ? { ...x, designation: e.currentTarget.value } : x)),
                          })
                        }
                        w={150}
                      />
                      <ActionIcon
                        variant="subtle"
                        color="gray"
                        aria-label="Remove line"
                        disabled={form.rules.length === 1}
                        onClick={() => setForm({ ...form, rules: form.rules.filter((_, j) => j !== i) })}
                      >
                        <IconTrash size={14} />
                      </ActionIcon>
                    </Group>
                  ))}
                  <Button
                    size="xs"
                    variant="subtle"
                    style={{ alignSelf: 'flex-start' }}
                    leftSection={<IconPlus {...ICON} />}
                    onClick={() => setForm({ ...form, rules: [...form.rules, { level: '', orgUnitId: null, designation: '' }] })}
                  >
                    Add a line
                  </Button>
                </Stack>
              ) : null}
              <Group justify="flex-end">
                <Button variant="default" onClick={() => setForm(null)}>
                  Cancel
                </Button>
                <Button loading={busy} disabled={!form.name.trim()} onClick={save}>
                  Save
                </Button>
              </Group>
            </Stack>
          </Paper>
        ) : (
          <Button style={{ alignSelf: 'flex-start' }} leftSection={<IconPlus {...ICON} />} onClick={() => setForm(blank(tab))}>
            Add
          </Button>
        )}
        <DataTable
          rows={rows}
          rowKey={(r) => r.id}
          loading={lists.loading}
          error={lists.error}
          onRetry={() => void lists.reload()}
          emptyTitle="Nothing added yet"
          columns={[
            {
              key: 'n',
              header: 'Name',
              render: (r) => (
                <div>
                  <Text size="sm">{r.name}</Text>
                  {describe(r) ? (
                    <Text size="xs" c="dimmed" lineClamp={2}>
                      {describe(r)}
                    </Text>
                  ) : null}
                </div>
              ),
            },
            { key: 'u', header: 'Resources', align: 'right', render: (r) => <span className="num">{r.resources}</span> },
            {
              key: 'a',
              header: '',
              align: 'right',
              render: (r) => (
                <Group gap={4} justify="flex-end" wrap="nowrap">
                  <Button
                    size="compact-xs"
                    variant="subtle"
                    onClick={() =>
                      setForm(
                        tab === 'access-groups'
                          ? { id: r.id, name: r.name, rules: r.rules?.length ? r.rules : blank(tab).rules }
                          : { id: r.id, name: r.name, body: r.body ?? '' },
                      )
                    }
                  >
                    Edit
                  </Button>
                  <Button size="compact-xs" variant="subtle" color="red" disabled={r.resources > 0} onClick={() => remove(r)}>
                    Remove
                  </Button>
                </Group>
              ),
            },
          ]}
        />
      </Stack>
    </Drawer>
  );
}
