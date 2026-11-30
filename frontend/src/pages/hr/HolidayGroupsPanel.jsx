import { Button, Group, Modal, MultiSelect, Stack, Text, TextInput } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { employees as empApi, settings } from '../../api';
import { holidayGroups } from '../../api/weeklyOff';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { SectionTitle } from '../../components/PageHeader';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const ICON = { size: 16, stroke: 1.6 };

/** A group in the edit form's shape (or a new one). */
export function groupForm(g) {
  return {
    id: g?.id,
    name: g?.name ?? '',
    note: g?.note ?? '',
    branchIds: (g?.branches ?? []).map((b) => b.id),
    employeeIds: (g?.employees ?? []).map((e) => e.id),
  };
}

/**
 * Holiday groups (Rigo's Holiday Groups): a name with the branches, and the people, who share holidays. A holiday limited
 * to a group is a holiday only for people placed in one of its branches that day, or named in it.
 */
export function HolidayGroupsPanel() {
  const q = useQuery(() => holidayGroups.list(), []);
  const branches = useQuery(() => settings.branches().catch(() => null), []);
  const people = useQuery(() => empApi.list({ status: 'active' }).catch(() => null), []);
  const [edit, setEdit] = useState(null);
  const [del, setDel] = useState(null);
  const [busy, setBusy] = useState(false);
  const groups = q.data?.groups ?? [];
  const save = async () => {
    setBusy(true);
    try {
      const { id, ...b } = edit;
      if (id) await holidayGroups.update(id, b);
      else await holidayGroups.create(b);
      toast.ok(id ? 'Holiday group saved. Its holidays are being recalculated.' : 'Holiday group added.');
      setEdit(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    try {
      await holidayGroups.remove(del.id);
      toast.ok(`${del.name} removed.`);
      setDel(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const nameList = (list) => list.map((x) => x.name).join(', ');
  return (
    <Stack gap="md">
      <SectionTitle
        actions={
          <Button leftSection={<IconPlus {...ICON} />} onClick={() => setEdit(groupForm(null))}>
            New holiday group
          </Button>
        }
        hint="A holiday for a group is a holiday only for people placed in its branches that day, or named in it. Everyone else is expected at work."
      >
        Holiday groups
      </SectionTitle>
      <DataTable
        rows={groups}
        rowKey={(g) => g.id}
        loading={q.loading}
        error={q.error}
        emptyTitle="No holiday groups yet"
        emptyHint="Add a group, such as the factory, then pick it when you add a holiday."
        onRowClick={(g) => setEdit(groupForm(g))}
        columns={[
          {
            key: 'name',
            header: 'Group',
            minWidth: 180,
            render: (g) => (
              <div>
                <Text size="sm" fw={500}>
                  {g.name}
                </Text>
                {g.note ? (
                  <Text size="xs" c="dimmed">
                    {g.note}
                  </Text>
                ) : null}
              </div>
            ),
          },
          {
            key: 'branches',
            header: 'Branches',
            minWidth: 220,
            render: (g) => <Text size="sm">{g.branches.length ? nameList(g.branches) : 'None'}</Text>,
          },
          {
            key: 'people',
            header: 'Named people',
            align: 'right',
            nowrap: true,
            render: (g) => <span className="num">{g.employees.length}</span>,
          },
          {
            key: 'holidays',
            header: 'Holidays',
            align: 'right',
            nowrap: true,
            render: (g) => <span className="num">{g.holidayCount}</span>,
          },
          {
            key: 'remove',
            header: '',
            width: 90,
            render: (g) => (
              <Button
                size="compact-sm"
                variant="subtle"
                color="gray"
                onClick={(e) => {
                  e.stopPropagation();
                  setDel(g);
                }}
              >
                Remove
              </Button>
            ),
          },
        ]}
      />
      <Modal opened={!!edit} onClose={() => setEdit(null)} title={edit?.id ? 'Edit holiday group' : 'New holiday group'} centered>
        {edit ? (
          <Stack>
            <TextInput label="Name" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.currentTarget.value })} required />
            <TextInput label="Note" value={edit.note} onChange={(e) => setEdit({ ...edit, note: e.currentTarget.value })} />
            <MultiSelect
              label="Branches"
              description="People placed in these branches on the day get the group's holidays."
              searchable
              data={(branches.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
              value={edit.branchIds}
              onChange={(v) => setEdit({ ...edit, branchIds: v })}
            />
            <MultiSelect
              label="People"
              description="Named people get the holidays wherever they are placed."
              searchable
              data={(people.data?.employees ?? []).map((e) => ({ value: e.id, label: `${e.name_en} (${e.emp_code})` }))}
              value={edit.employeeIds}
              onChange={(v) => setEdit({ ...edit, employeeIds: v })}
            />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setEdit(null)}>
                Cancel
              </Button>
              <Button loading={busy} disabled={!edit.name.trim()} onClick={save}>
                Save group
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Modal>
      <ConfirmDialog
        opened={!!del}
        onClose={() => setDel(null)}
        title={`Remove ${del?.name ?? 'holiday group'}?`}
        confirmLabel="Remove group"
        message="A group that a holiday still uses cannot be removed; cancel or change those holidays first."
        onConfirm={remove}
      />
    </Stack>
  );
}
