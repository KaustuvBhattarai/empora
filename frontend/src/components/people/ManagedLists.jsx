import { Button, Group, NumberInput, Select, Stack, Switch, Text, TextInput } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { people } from '../../api/people';
import { DataTable } from '../DataTable';
import { SectionTitle } from '../PageHeader';
import { StatusPill } from '../StatusBadge';
import { plural } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { LISTS, codeFor, itemBody, listOptions, listValue, unlistedText } from '../../lib/managedLists';
import { JOB_TYPES, jobTypeLabel } from '../../lib/jobArchitecture';
import { jobArchitecture } from '../../api/admin';

const ICON = { size: 16, stroke: 1.6 };

/**
 * One managed list of Employees › Org structure (docs/rigo-parity CH-3): Levels (ranked), Units or Locations. People
 * keep the level, unit and location text Rigo gave; an item links those whose text names it, and the texts that name
 * no item are listed under the table with a button to add each.
 */
function ManagedList({ list, branches }) {
  const spec = LISTS[list];
  const q = useQuery(() => people.listItems(list), [list]);
  const [edit, setEdit] = useState(null);
  const [busy, setBusy] = useState(false);
  const items = q.data?.items ?? [];
  const unlisted = q.data?.unlisted ?? [];
  const set = (k) => (v) => setEdit((e) => ({ ...e, [k]: v }));
  const save = async (draft = edit) => {
    setBusy(true);
    try {
      const body = itemBody(list, draft);
      if (draft.id) await people.updateListItem(list, draft.id, body);
      else await people.createListItem(list, body);
      toast.ok(`${draft.nameEn} saved`);
      setEdit(null);
      await q.reload();
    } catch (e) {
      toast.err(e, 'Not saved');
    } finally {
      setBusy(false);
    }
  };
  const removeLevel = async () => {
    setBusy(true);
    try {
      await jobArchitecture.deleteLevel(edit.id);
      toast.ok(`${edit.nameEn} deleted`);
      setEdit(null);
      await q.reload();
    } catch (e) {
      toast.err(e, 'Not deleted');
    } finally {
      setBusy(false);
    }
  };
  const columns = [
    {
      key: 'n',
      header: spec.one,
      render: (x) => (
        <div>
          <Text size="sm" fw={500}>
            {x.name_en}
          </Text>
          <Text size="xs" c="dimmed" ff="monospace">
            {x.code}
          </Text>
        </div>
      ),
    },
    ...(list === 'levels'
      ? [
          { key: 'r', header: 'Rank', align: 'right', render: (x) => <span className="num">{x.rank ?? '—'}</span> },
          { key: 't', header: 'Job type', render: (x) => jobTypeLabel(x.job_type) },
        ]
      : []),
    ...(list === 'locations'
      ? [{ key: 'b', header: 'Branch', render: (x) => branches.find((b) => b.id === x.branch_id)?.name_en ?? 'Any' }]
      : []),
    { key: 'h', header: 'People', align: 'right', render: (x) => <span className="num">{x.headcount}</span> },
    {
      key: 's',
      header: 'Status',
      render: (x) => <StatusPill tone={x.active ? 'success' : 'neutral'}>{x.active ? 'Active' : 'Inactive'}</StatusPill>,
    },
  ];
  return (
    <div id={list}>
      <SectionTitle
        hint={spec.hint}
        actions={
          <Button
            size="xs"
            leftSection={<IconPlus {...ICON} />}
            onClick={() => setEdit({ code: '', nameEn: '', rank: '', branchId: null, ...(list === 'levels' ? { jobType: null } : {}) })}
          >
            New {spec.one.toLowerCase()}
          </Button>
        }
      >
        {spec.title}
      </SectionTitle>
      <DataTable
        rows={items}
        rowKey={(x) => x.id}
        loading={q.loading}
        error={q.error}
        onRowClick={(x) =>
          setEdit({
            id: x.id,
            code: x.code,
            nameEn: x.name_en,
            rank: x.rank ?? '',
            branchId: x.branch_id ?? null,
            active: x.active,
            ...(list === 'levels' ? { jobType: x.job_type ?? null, headcount: x.headcount } : {}),
          })
        }
        emptyTitle={`No ${spec.title.toLowerCase()} yet`}
        emptyHint={spec.empty}
        columns={columns}
      />
      {unlisted.length ? (
        <Stack gap={6} mt="sm">
          <Text size="sm">{unlistedText(list, unlisted)}</Text>
          <Group gap="xs">
            {unlisted.slice(0, 12).map((u) => (
              <Button
                key={u.text}
                size="compact-xs"
                variant="default"
                leftSection={<IconPlus size={12} stroke={1.6} />}
                disabled={busy}
                onClick={() => save({ code: codeFor(u.text), nameEn: u.text, rank: '', branchId: null })}
              >
                {u.text} · {u.count} {plural(u.count, 'person', 'people')}
              </Button>
            ))}
          </Group>
        </Stack>
      ) : null}
      <Drawer
        opened={!!edit}
        onClose={() => setEdit(null)}
        size="sm"
        title={edit?.id ? `Edit ${spec.one.toLowerCase()}` : `New ${spec.one.toLowerCase()}`}
      >
        {edit ? (
          <Stack gap="md">
            <TextInput label="Name" required value={edit.nameEn} onChange={(e) => set('nameEn')(e.currentTarget.value)} />
            <TextInput
              label="Code"
              required
              description="Up to 20 characters."
              value={edit.code}
              onChange={(e) => set('code')(e.currentTarget.value)}
            />
            {list === 'levels' ? (
              <NumberInput
                label="Rank"
                description="Orders the levels in lists and reports: 1 is listed first."
                min={1}
                max={999}
                value={edit.rank}
                onChange={set('rank')}
              />
            ) : null}
            {list === 'levels' ? (
              <Select label="Job type" data={JOB_TYPES} value={edit.jobType ?? null} onChange={set('jobType')} clearable placeholder="—" />
            ) : null}
            {list === 'locations' ? (
              <Select
                label="Branch"
                data={branches.map((b) => ({ value: b.id, label: b.name_en }))}
                value={edit.branchId}
                onChange={set('branchId')}
                clearable
                placeholder="Any branch"
              />
            ) : null}
            {edit.id ? (
              <Switch label="Active" checked={edit.active !== false} onChange={(e) => set('active')(e.currentTarget.checked)} />
            ) : null}
            {edit.id ? (
              <Text size="xs" c="dimmed">
                Renaming it renames it on everyone who has it.
              </Text>
            ) : null}
            <Group justify="flex-end">
              {list === 'levels' && edit.id && !edit.headcount ? (
                // Only a level nobody holds and no job title is open to can go; the server says when it is in use.
                <Button variant="subtle" color="red" mr="auto" disabled={busy} onClick={removeLevel}>
                  Delete
                </Button>
              ) : null}
              <Button variant="default" onClick={() => setEdit(null)}>
                Cancel
              </Button>
              <Button loading={busy} onClick={() => save()} disabled={!edit.nameEn.trim() || !edit.code.trim()}>
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
    </div>
  );
}

/**
 * A person's level, unit or location chosen from its list (levels by rank). Their own text stays selectable when it is
 * not in the list, so saving the form keeps what Rigo recorded.
 */
export function ListSelect({ list, label, value, onChange, error, description, only }) {
  const q = useQuery(() => people.listItems(list), [list]);
  const items = q.data?.items ?? [];
  // `only`: the names this person may pick (a job title's levels, AD-11); their own value stays shown.
  const allowed = only ? new Set(only.map((n) => n.trim().toLowerCase())) : null;
  const shown = allowed ? items.filter((x) => allowed.has(x.name_en.trim().toLowerCase())) : items;
  const listed = new Set(items.map((x) => x.name_en.trim().toLowerCase()));
  const data = listOptions(shown, value).map((o) =>
    allowed && o.value === value && listed.has(String(value).trim().toLowerCase()) && !allowed.has(String(value).trim().toLowerCase())
      ? { ...o, label: `${value} (not one of the job title's levels)` }
      : o,
  );
  return (
    <Select
      label={label}
      description={description}
      data={data}
      value={listValue(items, value)}
      onChange={(v) => onChange(v ?? null)}
      error={error}
      searchable
      clearable
      nothingFoundMessage={`Not in the list of ${LISTS[list].title.toLowerCase()}`}
    />
  );
}

/** Levels, Units and Locations, in that order. */
export function ManagedLists({ branches = [] }) {
  return (
    <>
      <ManagedList list="levels" branches={branches} />
      <ManagedList list="business-units" branches={branches} />
      <ManagedList list="locations" branches={branches} />
    </>
  );
}
