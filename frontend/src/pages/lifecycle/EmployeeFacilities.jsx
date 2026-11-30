import { Button, Group, Modal, Select, SimpleGrid, Stack, Switch, Text, TextInput, Textarea } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { lifecycle } from '../../api/lifecycle';
import { DateField } from '../../components/BsDatePicker';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { DataTable } from '../../components/DataTable';
import { EmployeePicker } from '../../components/EmployeePicker';
import { SectionTitle } from '../../components/PageHeader';
import { StatusPill } from '../../components/StatusBadge';
import { fmtAd, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const ICON = { size: 16, stroke: 1.6 };
export const VEHICLE_TYPES = [
  { value: 'car', label: 'Car' },
  { value: 'jeep', label: 'Jeep' },
  { value: 'motorbike', label: 'Motorbike' },
  { value: 'scooter', label: 'Scooter' },
];
const VEHICLE_LABEL = Object.fromEntries(VEHICLE_TYPES.map((t) => [t.value, t.label]));

export const blankFacility = () => ({ name: '', description: '', startDate: todayNpt(), endDate: null, note: '' });

/** The facility form (Rigo's Facility: name, description, start, end, internal note); `withEmployee` adds the person. */
export function FacilityModal({ value, onClose, onSaved, withEmployee = false }) {
  const [f, setF] = useState(value);
  const [busy, setBusy] = useState(false);
  if (!f) return null;
  const editing = !!f.id;
  const body = {
    name: f.name.trim(),
    description: f.description?.trim() || null,
    startDate: f.startDate ?? null,
    endDate: f.endDate ?? null,
    note: f.note?.trim() || null,
  };
  const save = async () => {
    setBusy(true);
    try {
      if (editing) await lifecycle.updateFacility(f.id, body);
      else if (withEmployee) await lifecycle.addFacility({ ...body, employeeId: f.employeeId });
      else await lifecycle.addEmployeeFacility(f.employeeId, body);
      toast.ok(editing ? 'Facility updated.' : 'Facility added.');
      onClose();
      await onSaved();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened onClose={onClose} title={editing ? 'Edit facility' : 'Add facility'} centered size="lg">
      <Stack>
        {withEmployee && !editing ? (
          <EmployeePicker value={f.employeeId ?? null} onChange={(id) => setF({ ...f, employeeId: id })} required />
        ) : null}
        <TextInput
          label="Facility"
          placeholder="e.g. Staff quarters, Fuel allowance card"
          required
          maxLength={120}
          value={f.name}
          onChange={(e) => setF({ ...f, name: e.currentTarget.value })}
        />
        <Textarea
          label="Description"
          autosize
          minRows={1}
          value={f.description ?? ''}
          onChange={(e) => setF({ ...f, description: e.currentTarget.value })}
        />
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <DateField label="Start date" value={f.startDate} onChange={(v) => setF({ ...f, startDate: v })} />
          <DateField label="End date" value={f.endDate} onChange={(v) => setF({ ...f, endDate: v })} />
        </SimpleGrid>
        <Textarea
          label="Internal note"
          description="Seen by HR only."
          autosize
          minRows={1}
          value={f.note ?? ''}
          onChange={(e) => setF({ ...f, note: e.currentTarget.value })}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={!body.name || (withEmployee && !editing && !f.employeeId)} onClick={save}>
            {editing ? 'Save changes' : 'Add facility'}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

export const facilityFrom = (r) => ({
  id: r.id,
  employeeId: r.employee_id,
  name: r.name,
  description: r.description ?? '',
  startDate: r.start_date ?? null,
  endDate: r.end_date ?? null,
  note: r.note ?? '',
});

export const facilityColumns = ({ onEdit, onEnd, onRemove }) => [
  {
    key: 'name',
    header: 'Facility',
    render: (r) => (
      <div>
        <Text size="sm">{r.name}</Text>
        {r.description ? (
          <Text size="xs" c="dimmed">
            {r.description}
          </Text>
        ) : null}
      </div>
    ),
  },
  { key: 'from', header: 'From', render: (r) => <span className="num">{r.start_date ? fmtAd(r.start_date) : '—'}</span> },
  { key: 'to', header: 'To', render: (r) => <span className="num">{r.end_date ? fmtAd(r.end_date) : '—'}</span> },
  {
    key: 'state',
    header: 'Status',
    render: (r) => <StatusPill tone={r.current ? 'success' : 'neutral'}>{r.current ? 'Current' : 'Ended'}</StatusPill>,
  },
  {
    key: 'note',
    header: 'Internal note',
    render: (r) => (
      <Text size="sm" c={r.note ? undefined : 'dimmed'} lineClamp={2}>
        {r.note || '—'}
      </Text>
    ),
  },
  {
    key: 'act',
    header: '',
    align: 'right',
    render: (r) => (
      <Group gap={4} justify="flex-end" wrap="nowrap">
        <Button size="xs" variant="subtle" onClick={() => onEdit(r)}>
          Edit
        </Button>
        {r.current && !r.end_date ? (
          <Button size="xs" variant="subtle" onClick={() => onEnd(r)}>
            End
          </Button>
        ) : null}
        {onRemove ? (
          <Button size="xs" variant="subtle" color="red" onClick={() => onRemove(r)}>
            Remove
          </Button>
        ) : null}
      </Group>
    ),
  },
];

/** Employee record (Lifecycle tab, HR only): the person's facilities and personal vehicles, as Rigo's Profile › Assets. */
export function EmployeeFacilities({ employeeId }) {
  const fq = useQuery(() => lifecycle.employeeFacilities(employeeId), [employeeId]);
  const vq = useQuery(() => lifecycle.employeeVehicles(employeeId), [employeeId]);
  const [showEnded, setShowEnded] = useState(false);
  const [facility, setFacility] = useState(null);
  const [vehicle, setVehicle] = useState(null);
  const [removing, setRemoving] = useState(null);
  const rows = (fq.data?.facilities ?? []).filter((r) => showEnded || r.current);
  const ended = (fq.data?.facilities ?? []).filter((r) => !r.current).length;
  const end = async (r) => {
    try {
      await lifecycle.updateFacility(r.id, { endDate: todayNpt() });
      toast.ok('Facility ended.');
      await fq.reload();
    } catch (e) {
      toast.err(e);
    }
  };
  return (
    <Stack gap="lg">
      <div>
        <SectionTitle
          hint="Facilities given to this person. One whose end date has passed moves to history."
          actions={
            <Group gap="xs">
              {ended ? (
                <Switch
                  size="xs"
                  label={`Show ended (${ended})`}
                  checked={showEnded}
                  onChange={(e) => setShowEnded(e.currentTarget.checked)}
                />
              ) : null}
              <Button
                size="xs"
                variant="subtle"
                leftSection={<IconPlus {...ICON} />}
                onClick={() => setFacility({ ...blankFacility(), employeeId })}
              >
                Add facility
              </Button>
            </Group>
          }
        >
          Facilities
        </SectionTitle>
        <DataTable
          rows={rows}
          rowKey={(r) => r.id}
          loading={fq.loading}
          error={fq.error}
          onRetry={() => void fq.reload()}
          emptyTitle={ended && !showEnded ? 'No current facilities' : 'No facilities recorded'}
          columns={facilityColumns({
            onEdit: (r) => setFacility(facilityFrom(r)),
            onEnd: end,
            onRemove: (r) => setRemoving({ kind: 'facility', row: r }),
          })}
        />
      </div>
      <div>
        <SectionTitle
          hint="Seen by HR only."
          actions={
            <Button
              size="xs"
              variant="subtle"
              leftSection={<IconPlus {...ICON} />}
              onClick={() => setVehicle({ type: 'motorbike', brand: '', model: '', number: '' })}
            >
              Add vehicle
            </Button>
          }
        >
          Personal vehicles
        </SectionTitle>
        <DataTable
          rows={vq.data?.vehicles ?? []}
          rowKey={(r) => r.id}
          loading={vq.loading}
          error={vq.error}
          onRetry={() => void vq.reload()}
          emptyTitle="No personal vehicles recorded"
          columns={[
            { key: 'type', header: 'Type', render: (r) => VEHICLE_LABEL[r.vehicle_type] ?? r.vehicle_type },
            { key: 'brand', header: 'Brand', render: (r) => r.brand ?? '—' },
            { key: 'model', header: 'Model', render: (r) => r.model ?? '—' },
            { key: 'number', header: 'Number', render: (r) => <span className="num">{r.number ?? '—'}</span> },
            {
              key: 'act',
              header: '',
              align: 'right',
              render: (r) => (
                <Group gap={4} justify="flex-end" wrap="nowrap">
                  <Button
                    size="xs"
                    variant="subtle"
                    onClick={() =>
                      setVehicle({ id: r.id, type: r.vehicle_type, brand: r.brand ?? '', model: r.model ?? '', number: r.number ?? '' })
                    }
                  >
                    Edit
                  </Button>
                  <Button size="xs" variant="subtle" color="red" onClick={() => setRemoving({ kind: 'vehicle', row: r })}>
                    Remove
                  </Button>
                </Group>
              ),
            },
          ]}
        />
      </div>

      {facility ? <FacilityModal value={facility} onClose={() => setFacility(null)} onSaved={() => fq.reload()} /> : null}
      {vehicle ? (
        <VehicleModal employeeId={employeeId} value={vehicle} onClose={() => setVehicle(null)} onSaved={() => vq.reload()} />
      ) : null}
      <ConfirmDialog
        opened={!!removing}
        title={removing?.kind === 'vehicle' ? 'Remove vehicle' : 'Remove facility'}
        message={
          removing?.kind === 'vehicle'
            ? 'This removes the vehicle from the record. The removal is kept in the audit log.'
            : `This removes ${removing?.row.name ?? 'the facility'} from the record, current and history. To keep it in history, end it instead.`
        }
        confirmLabel="Remove"
        onClose={() => setRemoving(null)}
        onConfirm={async () => {
          try {
            if (removing.kind === 'vehicle') {
              await lifecycle.deleteVehicle(employeeId, removing.row.id);
              await vq.reload();
            } else {
              await lifecycle.deleteFacility(removing.row.id);
              await fq.reload();
            }
            toast.ok('Removed.');
          } catch (e) {
            toast.err(e);
          }
        }}
      />
    </Stack>
  );
}

function VehicleModal({ employeeId, value, onClose, onSaved }) {
  const [f, setF] = useState(value);
  const [busy, setBusy] = useState(false);
  const body = { type: f.type, brand: f.brand.trim() || null, model: f.model.trim() || null, number: f.number.trim() || null };
  return (
    <Modal opened onClose={onClose} title={f.id ? 'Edit vehicle' : 'Add vehicle'} centered>
      <Stack>
        <Select
          label="Type"
          required
          allowDeselect={false}
          value={f.type}
          onChange={(v) => v && setF({ ...f, type: v })}
          data={VEHICLE_TYPES}
        />
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <TextInput label="Brand" maxLength={80} value={f.brand} onChange={(e) => setF({ ...f, brand: e.currentTarget.value })} />
          <TextInput label="Model" maxLength={80} value={f.model} onChange={(e) => setF({ ...f, model: e.currentTarget.value })} />
        </SimpleGrid>
        <TextInput
          label="Vehicle number"
          placeholder="e.g. Ba 12 Pa 3456"
          maxLength={40}
          value={f.number}
          onChange={(e) => setF({ ...f, number: e.currentTarget.value })}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Cancel
          </Button>
          <Button
            loading={busy}
            onClick={async () => {
              setBusy(true);
              try {
                if (f.id) await lifecycle.updateVehicle(employeeId, f.id, body);
                else await lifecycle.addVehicle(employeeId, body);
                toast.ok(f.id ? 'Vehicle updated.' : 'Vehicle added.');
                onClose();
                await onSaved();
              } catch (e) {
                toast.err(e);
              } finally {
                setBusy(false);
              }
            }}
          >
            {f.id ? 'Save changes' : 'Add vehicle'}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
