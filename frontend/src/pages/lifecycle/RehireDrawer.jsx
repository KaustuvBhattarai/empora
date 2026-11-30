import { Alert, Button, Group, Select, SimpleGrid, Stack, Text, Textarea, TextInput } from '@mantine/core';
import { useEffect, useState } from 'react';
import { lifecycle } from '../../api/lifecycle';
import { people } from '../../api/people';
import { ApprovalChainPreview } from '../../components/ApprovalChainPreview';
import { DateField } from '../../components/BsDatePicker';
import { EmployeePicker } from '../../components/EmployeePicker';
import { ErrorState, LoadingState } from '../../components/feedback';
import { Drawer } from '../../components/Panel';
import { addDays, fmtAd, todayNpt } from '../../lib/format';
import { rehireBody, rehireMissing, splitUnit } from '../../lib/rehire';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';

const EMPLOYMENT = [
  { value: 'regular', label: 'Regular' },
  { value: 'work_based', label: 'Work-based' },
  { value: 'time_based', label: 'Time-based' },
  { value: 'casual', label: 'Casual' },
  { value: 'part_time', label: 'Part-time' },
];

function Section({ children }) {
  return (
    <Text fw={600} size="sm" mt="xs">
      {children}
    </Text>
  );
}

/**
 * RigoHR's Re-Hire on a completed exit (EV-11): the appointment (rehire date, letter number and date) and the new job
 * placement, started from the placement the person left with. With maker-checker on it waits for a second HR user.
 */
export function RehireDrawer({ exit, onClose, onDone }) {
  const id = exit?.id ?? null;
  const q = useQuery(() => (id ? lifecycle.rehireForm(id) : Promise.resolve(null)), [id]);
  const structure = useQuery(() => (id ? people.structure() : Promise.resolve(null)), [id]);
  const [f, setF] = useState(null);
  const [busy, setBusy] = useState(false);
  const units = structure.data?.units ?? [];
  useEffect(() => {
    if (!q.data || !structure.data) return;
    const d = q.data.defaults;
    const next = addDays(q.data.lastWorkingDay, 1);
    setF({
      rehireDate: next > todayNpt() ? next : todayNpt(),
      letterNumber: '',
      letterDate: null,
      jobLevel: d.jobLevel ?? '',
      designationId: d.designationId,
      workerCategoryId: d.workerCategoryId,
      branchId: d.branchId,
      ...splitUnit(structure.data.units, d.orgUnitId),
      workLocation: d.workLocation ?? '',
      managerId: d.managerId,
      employmentType: d.employmentType,
      grade: d.grade ?? '',
      note: '',
    });
  }, [q.data, structure.data]);
  const set = (k, v) => setF((x) => ({ ...x, [k]: v }));
  const needsCategory = !!q.data?.categories.length;
  const missing = f ? rehireMissing(f, needsCategory) : [];
  const save = async () => {
    setBusy(true);
    try {
      const r = await lifecycle.rehire(id, rehireBody(f));
      toast.ok(
        r.pending
          ? 'Sent for a second HR approval. The rehire is recorded once another HR user approves it.'
          : r.status === 'scheduled'
            ? `Rehire scheduled for ${fmtAd(f.rehireDate)}. It applies automatically on that day.`
            : 'Rehired. They can sign in again.',
      );
      onDone?.(r);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  const departments = units.filter((u) => !u.parent_id).map((u) => ({ value: u.id, label: u.name_en }));
  const subs = units.filter((u) => f?.departmentId && u.parent_id === f.departmentId).map((u) => ({ value: u.id, label: u.name_en }));
  return (
    <Drawer opened={!!id} onClose={onClose} position="right" size="md" title={exit ? `Rehire ${exit.name_en}` : 'Rehire'}>
      {q.error || structure.error ? (
        <ErrorState title="Could not open the rehire form" error={q.error || structure.error} onRetry={() => void q.reload()} />
      ) : !f ? (
        <LoadingState label="Opening the rehire form" />
      ) : !q.data.canRehire ? (
        <Alert variant="light" color="gray">
          {q.data.reason}
        </Alert>
      ) : (
        <Stack gap="sm">
          <Text size="sm" c="dimmed">
            Left on {fmtAd(q.data.lastWorkingDay)}. They become active again on the rehire date, with the placement below.
          </Text>
          <Section>Appointment</Section>
          <DateField label="Rehire date" required value={f.rehireDate} onChange={(v) => set('rehireDate', v)} />
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <TextInput
              label="Letter number"
              value={f.letterNumber}
              maxLength={60}
              onChange={(e) => set('letterNumber', e.currentTarget.value)}
            />
            <DateField label="Letter date" value={f.letterDate} onChange={(v) => set('letterDate', v)} />
          </SimpleGrid>
          <Section>Job placement</Section>
          <TextInput label="Level" required value={f.jobLevel} maxLength={80} onChange={(e) => set('jobLevel', e.currentTarget.value)} />
          <Select
            label="Job title"
            required
            searchable
            data={(structure.data?.designations ?? []).filter((d) => d.active).map((d) => ({ value: d.id, label: d.name_en }))}
            value={f.designationId}
            onChange={(v) => set('designationId', v)}
            nothingFoundMessage="Add job titles under Employees, Org structure"
          />
          {needsCategory ? (
            <Select
              label="Job status"
              required
              data={q.data.categories.map((c) => ({ value: c.id, label: c.name }))}
              value={f.workerCategoryId}
              onChange={(v) => set('workerCategoryId', v)}
            />
          ) : null}
          <Select
            label="Branch"
            required
            searchable
            data={(structure.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
            value={f.branchId}
            onChange={(v) => set('branchId', v)}
          />
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <Select
              label="Department"
              required
              searchable
              data={departments}
              value={f.departmentId}
              onChange={(v) => setF((x) => ({ ...x, departmentId: v, subId: null }))}
            />
            <Select
              label="Sub department"
              clearable
              searchable
              disabled={!subs.length}
              data={subs}
              value={f.subId}
              onChange={(v) => set('subId', v)}
            />
          </SimpleGrid>
          <TextInput label="Location" value={f.workLocation} maxLength={120} onChange={(e) => set('workLocation', e.currentTarget.value)} />
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <EmployeePicker label="Manager" value={f.managerId} onChange={(v) => set('managerId', v)} />
            <Select
              label="Employment type"
              clearable
              data={EMPLOYMENT}
              value={f.employmentType}
              onChange={(v) => set('employmentType', v)}
            />
          </SimpleGrid>
          <Textarea
            label="Note"
            autosize
            minRows={2}
            maxLength={1000}
            value={f.note}
            onChange={(e) => set('note', e.currentTarget.value)}
          />
          <ApprovalChainPreview objectType="rehire" employeeId={exit.employee_id} />
          {missing.length ? (
            <Text size="xs" c="dimmed">
              Still needed: {missing.join(', ')}.
            </Text>
          ) : null}
          <Group justify="flex-end" mt="sm">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button onClick={save} loading={busy} disabled={missing.length > 0}>
              Create and send
            </Button>
          </Group>
        </Stack>
      )}
    </Drawer>
  );
}
