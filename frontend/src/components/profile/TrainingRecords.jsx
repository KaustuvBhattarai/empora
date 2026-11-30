import { Autocomplete, Button, Checkbox, Group, NumberInput, Paper, SegmentedControl, Stack, Text, TextInput } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { learning } from '../../api/performance';
import { COUNTRIES } from '../../lib/backgroundRecords';
import { fmtAd } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { DateField } from '../BsDatePicker';
import { DataTable } from '../DataTable';
import { FileUpload } from '../FileUpload';
import { SectionTitle } from '../PageHeader';
import { Drawer } from '../Panel';
import { StatusPill } from '../StatusBadge';

const FUNDED = [
  { value: 'self', label: 'Self' },
  { value: 'company', label: 'Company' },
  { value: 'other', label: 'Other' },
];
const FUNDED_LABEL = Object.fromEntries(FUNDED.map((f) => [f.value, f.label]));
const STATUS = {
  completed: ['success', 'Completed'],
  enrolled: ['info', 'Enrolled'],
  pending_approval: ['warning', 'Waiting for approval'],
  rejected: ['danger', 'Rejected'],
  cancelled: ['neutral', 'Cancelled'],
  no_show: ['neutral', 'Did not attend'],
};
const blank = () => ({
  name: '',
  provider: '',
  country: 'Nepal',
  startDate: null,
  days: 1,
  fundedBy: 'company',
  cost: '',
  bond: false,
  bondMonths: 12,
  file: null,
});

function RecordForm({ employeeId, onClose, onSaved }) {
  const [f, setF] = useState(blank);
  const [busy, setBusy] = useState(false);
  const set = (patch) => setF((x) => ({ ...x, ...patch }));
  const ready = f.name.trim() && f.provider.trim() && f.startDate && f.days >= 1;
  const save = async () => {
    setBusy(true);
    try {
      await learning.recordTraining({
        employeeId,
        name: f.name.trim(),
        provider: f.provider.trim(),
        country: f.country.trim() || null,
        startDate: f.startDate,
        days: Number(f.days),
        fundedBy: f.fundedBy,
        cost: f.cost === '' || f.cost === null ? null : String(f.cost),
        bondMonths: f.bond ? Number(f.bondMonths) : null,
        fileId: f.file?.id ?? null,
      });
      toast.ok('Training recorded.');
      onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Drawer opened onClose={onClose} title="Record a past training" size="md">
      <Stack gap="sm">
        <TextInput label="Training name" required value={f.name} onChange={(e) => set({ name: e.currentTarget.value })} maxLength={200} />
        <TextInput
          label="Training provided by"
          description="The institution's name"
          required
          value={f.provider}
          onChange={(e) => set({ provider: e.currentTarget.value })}
          maxLength={200}
        />
        <Autocomplete label="Country" data={COUNTRIES} value={f.country} onChange={(v) => set({ country: v })} />
        <Group grow align="flex-start">
          <DateField label="Start date" required value={f.startDate} onChange={(v) => set({ startDate: v })} />
          <NumberInput label="Days" required min={1} max={3650} value={f.days} onChange={(v) => set({ days: v === '' ? 1 : Number(v) })} />
        </Group>
        <div>
          <Text size="sm" fw={500} mb={4}>
            Training funded by
          </Text>
          <SegmentedControl data={FUNDED} value={f.fundedBy} onChange={(v) => set({ fundedBy: v })} aria-label="Training funded by" />
        </div>
        <NumberInput
          label="Training cost (Rs)"
          min={0}
          decimalScale={2}
          thousandSeparator=","
          value={f.cost}
          onChange={(v) => set({ cost: v })}
        />
        <Checkbox label="Bond period" checked={f.bond} onChange={(e) => set({ bond: e.currentTarget.checked })} />
        {f.bond ? (
          <NumberInput
            label="Bond months"
            description="Counted from the training's last day"
            min={1}
            max={240}
            value={f.bondMonths}
            onChange={(v) => set({ bondMonths: v === '' ? 1 : Number(v) })}
          />
        ) : null}
        <FileUpload purpose="training_certificate" value={f.file} onChange={(file) => set({ file })} label="Upload document" />
        <Group justify="flex-end" mt="sm">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!ready} onClick={() => void save()}>
            Save
          </Button>
        </Group>
      </Stack>
    </Drawer>
  );
}

/** The person's trainings on their record: courses taken here and past trainings HR recorded (Rigo's Training). */
export function TrainingRecords({ employeeId, canEdit, style }) {
  const q = useQuery(() => learning.enrollments({ scope: 'all', employeeId }), [employeeId]);
  const [adding, setAdding] = useState(false);
  const rows = q.data?.enrollments ?? [];
  return (
    <Paper withBorder p="lg" style={style}>
      <SectionTitle
        hint="Trainings attended here and recorded from before."
        actions={
          canEdit ? (
            <Button size="compact-sm" variant="subtle" leftSection={<IconPlus size={14} />} onClick={() => setAdding(true)}>
              Record a past training
            </Button>
          ) : null
        }
      >
        Learning
      </SectionTitle>
      <DataTable
        rows={rows}
        rowKey={(r) => r.id}
        loading={q.loading}
        error={q.error}
        onRetry={() => void q.reload()}
        emptyTitle="No trainings yet"
        emptyHint="Courses taken here and past trainings appear here."
        columns={[
          {
            key: 'title',
            header: 'Training',
            render: (r) => (
              <Stack gap={0}>
                <Text size="sm">{r.title}</Text>
                {r.provider ? (
                  <Text size="xs" c="dimmed">
                    {r.provider}
                  </Text>
                ) : null}
              </Stack>
            ),
          },
          { key: 'start', header: 'Start', render: (r) => (r.started_on ? fmtAd(r.started_on) : '—'), nowrap: true },
          { key: 'days', header: 'Days', render: (r) => r.days ?? '—' },
          { key: 'country', header: 'Country', render: (r) => r.country ?? '—' },
          { key: 'funded', header: 'Funded by', render: (r) => FUNDED_LABEL[r.funded_by] ?? '—' },
          {
            key: 'cost',
            header: 'Cost',
            render: (r) => (Number(r.cost) ? `Rs ${Number(r.cost).toLocaleString('en-IN')}` : '—'),
            nowrap: true,
          },
          { key: 'bond', header: 'Bond ends', render: (r) => (r.bond_ends ? fmtAd(r.bond_ends) : '—'), nowrap: true },
          {
            key: 'status',
            header: 'Status',
            render: (r) => {
              const [tone, word] = STATUS[r.status] ?? ['neutral', r.status];
              return <StatusPill tone={tone}>{word}</StatusPill>;
            },
          },
        ]}
      />
      {adding ? (
        <RecordForm
          employeeId={employeeId}
          onClose={() => setAdding(false)}
          onSaved={() => {
            setAdding(false);
            void q.reload();
          }}
        />
      ) : null}
    </Paper>
  );
}
