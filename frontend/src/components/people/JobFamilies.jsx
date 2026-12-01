import { Button, Group, Stack, Switch, Text, TextInput } from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { jobArchitecture } from '../../api/admin';
import { DataTable } from '../DataTable';
import { SectionTitle } from '../PageHeader';
import { StatusPill } from '../StatusBadge';
import { familyBody } from '../../lib/jobArchitecture';
import { toast } from '../../lib/toast';

const ICON = { size: 16, stroke: 1.6 };

/**
 * Job families of Employees › Org structure (AD-11, Rigo's Job Family): a name and an optional code. One that job titles
 * use is switched off rather than deleted; it stays on those titles.
 */
export function JobFamilies({ q, onChanged }) {
  const [edit, setEdit] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setEdit((e) => ({ ...e, [k]: v }));
  const run = async (fn, done) => {
    setBusy(true);
    try {
      await fn();
      toast.ok(done);
      setEdit(null);
      await q.reload();
      onChanged?.();
    } catch (e) {
      toast.err(e, 'Not saved');
    } finally {
      setBusy(false);
    }
  };
  const save = () =>
    run(
      () => (edit.id ? jobArchitecture.updateFamily(edit.id, familyBody(edit)) : jobArchitecture.createFamily(familyBody(edit))),
      `${edit.nameEn.trim()} saved`,
    );
  return (
    <div id="families">
      <SectionTitle
        hint="Groups of related job titles, such as Finance or Production. A job title belongs to one family."
        actions={
          <Button size="xs" leftSection={<IconPlus {...ICON} />} onClick={() => setEdit({ code: '', nameEn: '' })}>
            New job family
          </Button>
        }
      >
        Job families
      </SectionTitle>
      <DataTable
        rows={q.data?.items ?? []}
        rowKey={(x) => x.id}
        loading={q.loading}
        error={q.error}
        onRowClick={(x) => setEdit({ id: x.id, code: x.code ?? '', nameEn: x.name_en, active: x.active, titles: x.titles })}
        emptyTitle="No job families yet"
        emptyHint="Add families to group your job titles; they are optional."
        columns={[
          {
            key: 'n',
            header: 'Job family',
            render: (x) => (
              <div>
                <Text size="sm" fw={500}>
                  {x.name_en}
                </Text>
                {x.code ? (
                  <Text size="xs" c="dimmed" ff="monospace">
                    {x.code}
                  </Text>
                ) : null}
              </div>
            ),
          },
          { key: 't', header: 'Job titles', align: 'right', render: (x) => <span className="num">{x.titles}</span> },
          {
            key: 's',
            header: 'Status',
            render: (x) => <StatusPill tone={x.active ? 'success' : 'neutral'}>{x.active ? 'Active' : 'Inactive'}</StatusPill>,
          },
        ]}
      />
      <Drawer opened={!!edit} onClose={() => setEdit(null)} size="sm" title={edit?.id ? 'Edit job family' : 'New job family'}>
        {edit ? (
          <Stack gap="md">
            <TextInput label="Name" required value={edit.nameEn} onChange={(e) => set('nameEn')(e.currentTarget.value)} maxLength={120} />
            <TextInput
              label="Code"
              description="Optional, up to 20 characters."
              value={edit.code}
              onChange={(e) => set('code')(e.currentTarget.value)}
              maxLength={20}
            />
            {edit.id ? (
              <Switch
                label="Active"
                description="An inactive family stays on its job titles but is not offered for others."
                checked={edit.active !== false}
                onChange={(e) => set('active')(e.currentTarget.checked)}
              />
            ) : null}
            <Group justify="flex-end">
              {edit.id && !edit.titles ? (
                <Button
                  variant="subtle"
                  color="red"
                  mr="auto"
                  disabled={busy}
                  onClick={() => run(() => jobArchitecture.deleteFamily(edit.id), `${edit.nameEn} deleted`)}
                >
                  Delete
                </Button>
              ) : null}
              <Button variant="default" onClick={() => setEdit(null)}>
                Cancel
              </Button>
              <Button loading={busy} onClick={save} disabled={!edit.nameEn.trim()}>
                Save
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
    </div>
  );
}
