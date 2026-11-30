import { Button, Group, Modal, Select, SimpleGrid, Stack, Text, TextInput } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { compliance } from '../../api/compliance';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { SectionTitle } from '../../components/PageHeader';
import { fmtDate } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const BLANK = { from: null, to: null, areaClass: null, branchId: null, province: '', district: '', localBody: '', note: '' };

/**
 * An employee's remote-area postings (PR-23), on their Pay tab: each stint with its dates, class and place. The tax
 * working deducts each stint's class amount for its days in the fiscal year (Payroll reports, Remote Area Employees).
 */
export function RemoteAreaPostings({ employeeId }) {
  const q = useQuery(() => compliance.remoteAreaPostings({ employeeId }), [employeeId]);
  const options = useQuery(() => compliance.filterOptions(), []);
  const branches = options.data?.branches ?? [];
  const [editing, setEditing] = useState(null);
  const [removing, setRemoving] = useState(null);
  const remove = async (p) => {
    if (removing !== p.id) {
      setRemoving(p.id);
      return;
    }
    setRemoving(null);
    try {
      await compliance.deleteRemoteAreaPosting(p.id);
      toast.ok('Posting removed.');
      void q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack gap="sm">
      <SectionTitle
        order={3}
        hint="Stints in a remote area, for the remote-area tax deduction. They replace the class on the profile for the years they cover."
        actions={
          <Button variant="default" size="xs" leftSection={<IconPlus size={14} stroke={1.6} />} onClick={() => setEditing({ ...BLANK })}>
            Add posting
          </Button>
        }
      >
        Remote-area postings
      </SectionTitle>
      <DataTable
        rows={q.data?.postings ?? []}
        rowKey={(p) => p.id}
        loading={q.loading}
        error={q.error}
        emptyTitle="No remote-area postings"
        emptyHint="Add one when this person works in a remote area."
        columns={[
          { key: 'from', header: 'From', render: (p) => fmtDate(p.from) },
          { key: 'to', header: 'To', render: (p) => (p.to ? fmtDate(p.to) : 'Continuing') },
          { key: 'areaClass', header: 'Class', render: (p) => `Class ${p.areaClass}` },
          {
            key: 'place',
            header: 'Place',
            render: (p) => [p.localBody, p.district, p.province].filter(Boolean).join(', ') || p.branch || '',
          },
          {
            key: 'act',
            header: '',
            align: 'right',
            render: (p) => (
              <Group gap={4} justify="flex-end" wrap="nowrap">
                <Button
                  size="compact-xs"
                  variant="subtle"
                  onClick={() =>
                    setEditing({
                      ...p,
                      province: p.province ?? '',
                      district: p.district ?? '',
                      localBody: p.localBody ?? '',
                      note: p.note ?? '',
                    })
                  }
                >
                  Edit
                </Button>
                <Button size="compact-xs" variant="subtle" color="red" onClick={() => remove(p)}>
                  {removing === p.id ? 'Confirm removal' : 'Remove'}
                </Button>
              </Group>
            ),
          },
        ]}
      />
      <PostingModal
        employeeId={employeeId}
        posting={editing}
        branches={branches}
        onClose={() => setEditing(null)}
        onSaved={() => {
          setEditing(null);
          void q.reload();
        }}
      />
    </Stack>
  );
}

function PostingModal({ employeeId, posting, branches, onClose, onSaved }) {
  const [v, setV] = useState(BLANK);
  const [seen, setSeen] = useState(null);
  const [busy, setBusy] = useState(false);
  if (posting && seen !== posting) {
    setSeen(posting);
    setV(posting);
  }
  const set = (k) => (x) => setV((cur) => ({ ...cur, [k]: x }));
  const text = (k) => (e) => set(k)(e.currentTarget.value);
  const save = async () => {
    setBusy(true);
    const body = {
      employeeId,
      from: v.from,
      to: v.to || null,
      areaClass: v.areaClass,
      branchId: v.branchId || null,
      province: v.province,
      district: v.district,
      localBody: v.localBody,
      note: v.note,
    };
    try {
      await (posting.id ? compliance.updateRemoteAreaPosting(posting.id, body) : compliance.addRemoteAreaPosting(body));
      toast.ok('Posting saved.');
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={!!posting} onClose={onClose} title={posting?.id ? 'Edit remote-area posting' : 'Add remote-area posting'}>
      <Stack>
        <SimpleGrid cols={2}>
          <DateField label="From" value={v.from} onChange={set('from')} required />
          <DateField label="To" description="Leave empty while it lasts." value={v.to} onChange={set('to')} />
        </SimpleGrid>
        <Select
          label="Class"
          data={['A', 'B', 'C', 'D', 'E'].map((c) => ({ value: c, label: `Class ${c}` }))}
          value={v.areaClass}
          onChange={set('areaClass')}
          required
        />
        <Select
          label="Branch"
          description="Its province, district and municipality fill the place when left empty."
          data={branches.map((b) => ({ value: b.id, label: b.name }))}
          value={v.branchId}
          onChange={set('branchId')}
          clearable
          searchable
        />
        <SimpleGrid cols={{ base: 1, sm: 3 }}>
          <TextInput label="Province" value={v.province} onChange={text('province')} maxLength={80} />
          <TextInput label="District" value={v.district} onChange={text('district')} maxLength={80} />
          <TextInput label="Local body" value={v.localBody} onChange={text('localBody')} maxLength={120} />
        </SimpleGrid>
        <TextInput label="Note" value={v.note} onChange={text('note')} maxLength={500} />
        <Text size="xs" c="dimmed">
          A person&rsquo;s postings cannot overlap. The change is kept in the audit log.
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!v.from || !v.areaClass} onClick={save}>
            Save
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
