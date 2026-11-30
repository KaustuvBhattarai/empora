import { Anchor, Button, Group, Modal, SegmentedControl, Select, Stack, Text, Textarea, TextInput } from '@mantine/core';
import { IconPlus, IconSearch } from '@tabler/icons-react';
import { useMemo, useState } from 'react';
import { headLetterUrl, people } from '../../api/people';
import { ApprovalChainPreview } from '../../components/ApprovalChainPreview';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { FileUpload } from '../../components/FileUpload';
import { PageHeader } from '../../components/PageHeader';
import { Drawer } from '../../components/Panel';
import { StatusPill } from '../../components/StatusBadge';
import { fmtAd } from '../../lib/format';
import { HEAD_KINDS, HEAD_TABS, headActions, headBody, headForm, headFormReady, headQuery, headState } from '../../lib/heads';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { useUrlFilters } from '../../lib/useUrlFilters';

const dash = (v) => v || '—';

/** The appointment form: a new request, or a change to one that still waits for approval. */
function HeadForm({ opened, scope, row, structure, onClose, onSaved }) {
  const [form, setForm] = useState(() => headForm(scope, row));
  const [busy, setBusy] = useState(false);
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const places =
    form.scope === 'branch'
      ? structure.branches.map((b) => ({ value: b.id, label: b.name_en }))
      : structure.units.map((u) => ({ value: u.id, label: u.name_en }));
  const current = (form.scope === 'branch' ? structure.branches : structure.units).find((p) => p.id === form.placeId);
  const save = async () => {
    setBusy(true);
    try {
      if (row) await people.updateHead(row.id, headBody(form));
      else await people.createHead(headBody(form));
      toast.ok(row ? 'Request changed.' : 'Sent for approval.');
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened={opened} onClose={onClose} title={row ? 'Change the request' : 'New appointment'} size="md">
      <Stack gap="sm">
        <SegmentedControl
          value={form.scope}
          onChange={(v) => set({ scope: v, placeId: null })}
          aria-label="Head of"
          data={[
            { value: 'branch', label: 'Branch manager' },
            { value: 'unit', label: 'Department head' },
          ]}
        />
        <Select
          label={form.scope === 'branch' ? 'Branch' : 'Department'}
          required
          searchable
          data={places}
          value={form.placeId}
          onChange={(v) => set({ placeId: v })}
          description={current ? `Current head: ${current.head_name ?? 'none'}` : undefined}
        />
        <EmployeePicker required value={form.employeeId} onChange={(v) => set({ employeeId: v })} />
        <SegmentedControl value={form.kind} onChange={(v) => set({ kind: v })} aria-label="Type" data={HEAD_KINDS} />
        <TextInput label="Reason" value={form.reason} onChange={(e) => set({ reason: e.currentTarget.value })} maxLength={500} />
        <Group grow align="flex-start">
          <DateField label="Effective date" required value={form.startDate} onChange={(v) => set({ startDate: v })} />
          <DateField
            label="End on"
            description="Leave empty for no end date"
            value={form.endDate}
            onChange={(v) => set({ endDate: v })}
            clearable
          />
        </Group>
        <TextInput label="Letter no." value={form.letterNo} onChange={(e) => set({ letterNo: e.currentTarget.value })} maxLength={60} />
        <FileUpload purpose="head_letter" value={form.file} onChange={(file) => set({ file })} label="Attach the letter" />
        <Textarea label="Note" autosize minRows={2} value={form.note} onChange={(e) => set({ note: e.currentTarget.value })} />
        {form.employeeId ? <ApprovalChainPreview objectType="head_assignment" employeeId={form.employeeId} /> : null}
        <Group justify="flex-end" mt="sm">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!headFormReady(form)} onClick={() => void save()}>
            {row ? 'Save' : 'Send for approval'}
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

/** Ending an appointment waits for its own approval (Rigo's completion). */
function CompleteDialog({ row, onClose, onSaved }) {
  const [endDate, setEndDate] = useState(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      await people.completeHead(row.id, { endDate, note: note.trim() || null });
      toast.ok('Completion sent for approval.');
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={Boolean(row)} onClose={onClose} title={<Text fw={600}>Complete the appointment</Text>} centered>
      {row ? (
        <Stack gap="sm">
          <Text size="sm">
            {row.employeeName}, {row.kindLabel.toLowerCase()} {row.role.toLowerCase()} of {row.placeName} since {fmtAd(row.startDate)}.
          </Text>
          <DateField label="Last day" required value={endDate} onChange={setEndDate} />
          <Textarea label="Note" autosize minRows={2} value={note} onChange={(e) => setNote(e.currentTarget.value)} />
          <ApprovalChainPreview objectType="head_completion" employeeId={row.employeeId} />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button loading={busy} disabled={!endDate} onClick={() => void save()}>
              Send for approval
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Modal>
  );
}

function Facts({ row }) {
  const s = headState(row.state);
  const lines = [
    ['Role', `${row.kindLabel} ${row.role.toLowerCase()}`],
    [row.scope === 'branch' ? 'Branch' : 'Department', row.placeName],
    ['Employee', `${row.employeeName} (${row.empCode})`],
    ['Effective date', fmtAd(row.startDate)],
    ['End on', row.endDate ? fmtAd(row.endDate) : 'No end date'],
    ['Reason', dash(row.reason)],
    ['Letter no.', dash(row.letterNo)],
    ['Requested by', dash(row.requestedBy)],
    ['Note', dash(row.note)],
  ];
  if (row.completionEnd)
    lines.push(['Completion asked for', `${fmtAd(row.completionEnd)}${row.completionNote ? `: ${row.completionNote}` : ''}`]);
  return (
    <Stack gap="xs">
      <StatusPill tone={s.tone}>{s.label}</StatusPill>
      {lines.map(([k, v]) => (
        <Group key={k} gap="md" wrap="nowrap" align="flex-start">
          <Text size="sm" c="dimmed" w={140}>
            {k}
          </Text>
          <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
            {v}
          </Text>
        </Group>
      ))}
      {row.fileId ? (
        <Anchor href={headLetterUrl(row.id)} target="_blank" rel="noreferrer" size="sm">
          Open the letter
        </Anchor>
      ) : null}
    </Stack>
  );
}

/** People › Employees › Heads: Rigo's Assignment (branch managers, department heads and their history). */
export default function HeadsPage() {
  const [f, setFilters] = useUrlFilters({ tab: 'branch', q: '', branchId: '', orgUnitId: '', kind: '' });
  const tab = HEAD_TABS.some((t) => t.value === f.tab) ? f.tab : 'branch';
  const structure = useQuery(() => people.structure(), []);
  const q = useQuery(() => people.heads(headQuery(tab, f)), [tab, f.q, f.branchId, f.orgUnitId, f.kind]);
  const [form, setForm] = useState(null); // { row } for a change, {} for a new one
  const [viewing, setViewing] = useState(null);
  const [completing, setCompleting] = useState(null);
  const [withdrawing, setWithdrawing] = useState(null);
  const s = structure.data ?? { branches: [], units: [] };
  const rows = q.data?.heads ?? [];
  const branchOptions = useMemo(() => s.branches.map((b) => ({ value: b.id, label: b.name_en })), [s.branches]);
  const unitOptions = useMemo(() => s.units.map((u) => ({ value: u.id, label: u.name_en })), [s.units]);
  const saved = () => {
    setForm(null);
    setCompleting(null);
    void q.reload();
  };

  const columns = [
    { key: 'letter', header: 'Letter no.', render: (r) => dash(r.letterNo), csv: (r) => r.letterNo ?? '', nowrap: true },
    {
      key: 'place',
      header: tab === 'unit' ? 'Department' : tab === 'branch' ? 'Branch' : 'Branch or department',
      render: (r) => r.placeName,
      sortValue: (r) => r.placeName,
      csv: (r) => r.placeName,
    },
    {
      key: 'employee',
      header: 'Employee',
      render: (r) => (
        <Stack gap={0}>
          <Text size="sm">{r.employeeName}</Text>
          <Text size="xs" c="dimmed">
            {r.empCode}
          </Text>
        </Stack>
      ),
      sortValue: (r) => r.employeeName,
      csv: (r) => `${r.employeeName} (${r.empCode})`,
    },
    { key: 'kind', header: 'Type', render: (r) => r.kindLabel, csv: (r) => r.kindLabel },
    {
      key: 'start',
      header: 'Start',
      render: (r) => fmtAd(r.startDate),
      sortValue: (r) => r.startDate,
      csv: (r) => fmtAd(r.startDate),
      nowrap: true,
    },
    {
      key: 'end',
      header: 'End',
      render: (r) => (r.endDate ? fmtAd(r.endDate) : '—'),
      sortValue: (r) => r.endDate ?? '9999',
      csv: (r) => (r.endDate ? fmtAd(r.endDate) : ''),
      nowrap: true,
    },
    { key: 'request', header: 'Requested by', render: (r) => dash(r.requestedBy), csv: (r) => r.requestedBy ?? '' },
    {
      key: 'status',
      header: 'Status',
      render: (r) => {
        const st = headState(r.state);
        return <StatusPill tone={st.tone}>{st.label}</StatusPill>;
      },
      csv: (r) => headState(r.state).label,
      nowrap: true,
    },
    {
      key: 'actions',
      header: '',
      render: (r) => {
        const can = headActions(r);
        return (
          <Group gap={4} wrap="nowrap" justify="flex-end">
            <Button size="compact-xs" variant="subtle" onClick={() => setViewing(r)}>
              View
            </Button>
            {can.complete ? (
              <Button size="compact-xs" variant="subtle" onClick={() => setCompleting(r)}>
                Complete
              </Button>
            ) : null}
            {can.edit ? (
              <Button size="compact-xs" variant="subtle" onClick={() => setForm({ row: r })}>
                Edit
              </Button>
            ) : null}
            {can.withdraw ? (
              <Button size="compact-xs" variant="subtle" color="red" onClick={() => setWithdrawing(r)}>
                Delete
              </Button>
            ) : null}
          </Group>
        );
      },
    },
  ];

  return (
    <>
      <PageHeader
        title="Heads"
        subtitle="Branch managers and department heads, regular or acting. Each appointment and its end go through approval; the head in force approves for the branch or department."
        actions={
          <Button leftSection={<IconPlus size={16} />} onClick={() => setForm({})} disabled={!structure.data}>
            New appointment
          </Button>
        }
      />
      <Stack gap="md">
        <SegmentedControl
          value={tab}
          onChange={(v) => setFilters({ tab: v, orgUnitId: '' })}
          aria-label="Which heads"
          style={{ alignSelf: 'flex-start' }}
          data={HEAD_TABS}
        />
        <Group gap="sm" align="flex-end">
          <TextInput
            label="Search"
            placeholder="Name, code, place or letter"
            leftSection={<IconSearch size={14} />}
            value={f.q}
            onChange={(e) => setFilters({ q: e.currentTarget.value })}
            w={240}
          />
          <Select
            label="Branch"
            clearable
            searchable
            data={branchOptions}
            value={f.branchId || null}
            onChange={(v) => setFilters({ branchId: v ?? '' })}
            w={200}
          />
          {tab !== 'branch' ? (
            <Select
              label="Department"
              clearable
              searchable
              data={unitOptions}
              value={f.orgUnitId || null}
              onChange={(v) => setFilters({ orgUnitId: v ?? '' })}
              w={200}
            />
          ) : null}
          <Select label="Type" clearable data={HEAD_KINDS} value={f.kind || null} onChange={(v) => setFilters({ kind: v ?? '' })} w={140} />
        </Group>
        <DataTable
          rows={rows}
          rowKey={(r) => r.id}
          loading={q.loading}
          error={q.error}
          onRetry={() => void q.reload()}
          emptyTitle={tab === 'history' ? 'No past heads yet' : 'No appointments'}
          emptyHint={tab === 'history' ? 'Ended, rejected and withdrawn appointments appear here.' : 'Appoint a head with New appointment.'}
          columns={columns}
          exportCsv={{ filename: tab === 'history' ? 'head-history' : tab === 'unit' ? 'department-heads' : 'branch-managers' }}
        />
      </Stack>
      {form && structure.data ? (
        <HeadForm
          opened
          scope={tab === 'unit' ? 'unit' : 'branch'}
          row={form.row ?? null}
          structure={structure.data}
          onClose={() => setForm(null)}
          onSaved={saved}
        />
      ) : null}
      <Drawer opened={Boolean(viewing)} onClose={() => setViewing(null)} title="Appointment" size="md">
        {viewing ? <Facts row={viewing} /> : null}
      </Drawer>
      <CompleteDialog row={completing} onClose={() => setCompleting(null)} onSaved={saved} />
      <ConfirmDialog
        opened={Boolean(withdrawing)}
        title="Delete this request?"
        message="It is withdrawn from approval and kept in the history."
        confirmLabel="Delete"
        onConfirm={async () => {
          try {
            await people.withdrawHead(withdrawing.id);
            toast.ok('Request withdrawn.');
            setWithdrawing(null);
            void q.reload();
          } catch (e) {
            toast.err(e);
          }
        }}
        onClose={() => setWithdrawing(null)}
      />
    </>
  );
}
