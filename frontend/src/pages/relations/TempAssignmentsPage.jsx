import {
  Anchor,
  Button,
  Group,
  Menu,
  Modal,
  NumberInput,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { IconDots, IconDownload, IconPlus } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { people } from '../../api/people';
import { relations } from '../../api/relations';
import { DateField } from '../../components/BsDatePicker';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { FileUpload } from '../../components/FileUpload';
import { PageHeader } from '../../components/PageHeader';
import { CategoryBadge, StatusPill } from '../../components/StatusBadge';
import { assignmentForm, assignmentReady, assignmentStatus, assignmentBody } from '../../lib/tempAssignments';
import { fmtAd } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

/**
 * Add or change an acting or deputation assignment, as RigoHR's forms: reason, the position or place, acting level,
 * dates, letter number and its file, commute days for a deputation, note. `editing` is an assignment waiting for
 * approval.
 */
export function AssignmentForm({ opened, onClose, onSaved, employeeId, editing = null }) {
  const structure = useQuery(() => people.structure(), [opened], { enabled: opened });
  const [f, setF] = useState(() => assignmentForm(editing, employeeId));
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (opened) setF(assignmentForm(editing, employeeId));
  }, [opened, editing, employeeId]);
  const s = structure.data;
  const ok = assignmentReady(f);
  const save = async () => {
    setBusy(true);
    try {
      const body = assignmentBody(f);
      if (editing) {
        await relations.updateAssignment(editing.id, body);
        toast.ok('Saved.');
      } else {
        const r = await relations.addAssignment({ employeeId: f.emp, kind: f.kind, ...body });
        toast.ok(r.pending ? 'Sent for approval.' : 'Saved.');
      }
      onSaved();
      onClose();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title={editing ? 'Change the request' : 'Acting or deputation'} centered size="lg">
      <Stack>
        {employeeId || editing ? null : <EmployeePicker value={f.emp} onChange={(v) => setF({ ...f, emp: v })} required />}
        {editing ? null : (
          <SegmentedControl
            value={f.kind}
            onChange={(v) => setF({ ...f, kind: v })}
            data={[
              { value: 'acting', label: 'Acting in a position' },
              { value: 'deputation', label: 'Deputed elsewhere' },
            ]}
          />
        )}
        <TextInput label="Reason" value={f.reason} maxLength={500} onChange={(e) => setF({ ...f, reason: e.currentTarget.value })} />
        {f.kind === 'acting' ? (
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <Select
              label="Acting job title"
              searchable
              required
              value={f.designationId}
              onChange={(v) => setF({ ...f, designationId: v })}
              data={(s?.designations ?? []).filter((d) => d.active).map((d) => ({ value: d.id, label: d.name_en }))}
            />
            <TextInput
              label="Acting level"
              value={f.jobLevel}
              maxLength={80}
              onChange={(e) => setF({ ...f, jobLevel: e.currentTarget.value })}
            />
          </SimpleGrid>
        ) : (
          <SimpleGrid cols={{ base: 1, sm: 3 }}>
            <Select
              label="Deputed to branch"
              clearable
              value={f.branchId}
              onChange={(v) => setF({ ...f, branchId: v })}
              data={(s?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
            />
            <Select
              label="Department"
              clearable
              searchable
              value={f.orgUnitId}
              onChange={(v) => setF({ ...f, orgUnitId: v })}
              data={(s?.units ?? []).map((u) => ({ value: u.id, label: u.name_en }))}
            />
            <NumberInput
              label="Commute days"
              min={0}
              max={366}
              allowDecimal={false}
              clampBehavior="strict"
              value={f.commuteDays ?? ''}
              onChange={(v) => setF({ ...f, commuteDays: v === '' ? null : Number(v) })}
            />
          </SimpleGrid>
        )}
        <Group grow>
          <DateField label="Effective date" value={f.start} onChange={(v) => setF({ ...f, start: v })} required />
          <DateField
            label="Till date"
            value={f.end}
            onChange={(v) => setF({ ...f, end: v })}
            {...(f.start ? { minDate: f.start } : {})}
            required
          />
        </Group>
        <Group grow align="flex-end">
          <TextInput
            label="Letter number"
            value={f.letterNo}
            maxLength={60}
            onChange={(e) => setF({ ...f, letterNo: e.currentTarget.value })}
          />
          <FileUpload purpose="career_event" label="Upload the letter" value={f.file} onChange={(file) => setF({ ...f, file })} />
        </Group>
        <Textarea
          label="Note (optional)"
          value={f.note}
          onChange={(e) => setF({ ...f, note: e.currentTarget.value })}
          autosize
          maxLength={500}
        />
        <Text size="xs" c="dimmed">
          The permanent designation and placement do not change. The assignment shows in the directory and ends by itself. With an approval
          flow for it (Settings, Approval flows), it starts once approved.
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!ok} onClick={() => void save()}>
            Save
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

export const assignmentWhere = (a) =>
  a.kind === 'acting' ? (a.designation ?? '') : [a.branch_name, a.unit_name].filter(Boolean).join(', ');

const STATUSES = [
  { value: 'active', label: 'Current' },
  { value: 'pending', label: 'Waiting' },
  { value: 'all', label: 'All' },
];

/** HR: people acting in another position or deputed to another branch or department for a while (CH-9). */
export default function TempAssignmentsPage() {
  const [f, setFilters] = useUrlFilters({ status: 'active', kind: '', branchId: '', orgUnitId: '', level: '' });
  const status = STATUSES.some((s) => s.value === f.status) ? f.status : 'active';
  const query = { status, kind: f.kind, branchId: f.branchId, orgUnitId: f.orgUnitId, level: f.level.trim() };
  const key = JSON.stringify(query);
  const q = useQuery(() => relations.assignments(query), [key]);
  const structure = useQuery(() => people.structure(), []);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState(null);
  const [level, setLevel] = useState(f.level);
  useEffect(() => {
    const t = setTimeout(() => {
      if (level.trim() !== f.level.trim()) setFilters({ level: level.trim() });
    }, 300);
    return () => clearTimeout(t);
  }, [level]); // eslint-disable-line react-hooks/exhaustive-deps
  const end = async (a, cancel) => {
    try {
      const r = await relations.endAssignment(a.id, cancel ? { cancel: true } : {});
      toast.ok(r.pending ? 'Sent for approval.' : a.status === 'pending' ? 'Withdrawn.' : cancel ? 'Cancelled.' : 'Ended today.');
      await q.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  const s = structure.data;
  return (
    <Stack gap="lg">
      <PageHeader
        title="Acting and deputation"
        subtitle="Temporary roles: someone acting as a department head while the post is vacant, or deputed to another branch."
        actions={
          <>
            <Button
              variant="default"
              leftSection={<IconDownload size={16} stroke={1.6} />}
              onClick={() => void relations.assignmentsCsv(query).catch((e) => toast.err(e))}
            >
              Download
            </Button>
            <Button leftSection={<IconPlus size={16} stroke={1.6} />} onClick={() => setAdding(true)}>
              Add
            </Button>
          </>
        }
      />
      <Group gap="sm" align="flex-end" wrap="wrap">
        <SegmentedControl value={status} onChange={(v) => setFilters({ status: v })} aria-label="Which temporary roles" data={STATUSES} />
        <Select
          aria-label="Type"
          placeholder="Acting and deputation"
          clearable
          w={200}
          data={[
            { value: 'acting', label: 'Acting' },
            { value: 'deputation', label: 'Deputation' },
          ]}
          value={f.kind || null}
          onChange={(v) => setFilters({ kind: v ?? '' })}
        />
        <Select
          aria-label="Branch"
          placeholder="All branches"
          clearable
          searchable
          w={180}
          data={(s?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
          value={f.branchId || null}
          onChange={(v) => setFilters({ branchId: v ?? '' })}
        />
        <Select
          aria-label="Department"
          placeholder="All departments"
          clearable
          searchable
          w={200}
          data={(s?.units ?? []).map((u) => ({ value: u.id, label: u.name_en }))}
          value={f.orgUnitId || null}
          onChange={(v) => setFilters({ orgUnitId: v ?? '' })}
        />
        <TextInput aria-label="Level" placeholder="Level" w={140} value={level} onChange={(e) => setLevel(e.currentTarget.value)} />
      </Group>
      <DataTable
        rows={q.data?.assignments ?? []}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        emptyTitle="No temporary roles"
        emptyHint="Add one when someone covers a post or works from another branch for a period."
        columns={[
          {
            key: 'e',
            header: 'Employee',
            render: (r) => (
              <>
                <Text size="sm">{r.employee_name}</Text>
                <Text size="xs" c="dimmed">
                  {r.emp_code}
                </Text>
              </>
            ),
          },
          {
            key: 'k',
            header: 'Type',
            render: (r) => <CategoryBadge>{r.kind === 'acting' ? 'Acting' : 'Deputation'}</CategoryBadge>,
          },
          {
            key: 'l',
            header: 'Letter',
            render: (r) =>
              r.file ? (
                <Anchor size="sm" href={relations.assignmentFileUrl(r.id)} target="_blank" rel="noopener">
                  {r.letter_no || r.file.filename}
                </Anchor>
              ) : (
                (r.letter_no ?? '—')
              ),
          },
          { key: 'lv', header: 'Acting level', render: (r) => r.job_level ?? '—' },
          { key: 'w', header: 'Acting title or deputed to', render: assignmentWhere },
          { key: 'st', header: 'Start', render: (r) => <span className="num">{fmtAd(r.start_date)}</span> },
          { key: 'en', header: 'End', render: (r) => <span className="num">{fmtAd(r.end_date)}</span> },
          {
            key: 's',
            header: 'Status',
            render: (r) => {
              const st = assignmentStatus(r);
              return <StatusPill tone={st.tone}>{st.label}</StatusPill>;
            },
          },
          {
            key: 'a',
            header: '',
            align: 'right',
            render: (r) =>
              r.status === 'active' || r.status === 'pending' ? (
                <Menu position="bottom-end">
                  <Menu.Target>
                    <Button size="compact-xs" variant="subtle" color="gray" aria-label={`Actions for ${r.employee_name}`}>
                      <IconDots size={16} />
                    </Button>
                  </Menu.Target>
                  <Menu.Dropdown>
                    {r.status === 'pending' ? (
                      <>
                        <Menu.Item onClick={() => setEditing(r)}>Change</Menu.Item>
                        <Menu.Item color="red" onClick={() => end(r, true)}>
                          Withdraw
                        </Menu.Item>
                      </>
                    ) : r.end_request ? (
                      <Menu.Item disabled>Ending waits for approval</Menu.Item>
                    ) : (
                      <>
                        <Menu.Item onClick={() => end(r, false)}>End today</Menu.Item>
                        <Menu.Item color="red" onClick={() => end(r, true)}>
                          Cancel
                        </Menu.Item>
                      </>
                    )}
                  </Menu.Dropdown>
                </Menu>
              ) : null,
          },
        ]}
      />
      <AssignmentForm
        opened={adding || !!editing}
        editing={editing}
        onClose={() => {
          setAdding(false);
          setEditing(null);
        }}
        onSaved={() => {
          void q.reload();
        }}
      />
    </Stack>
  );
}
