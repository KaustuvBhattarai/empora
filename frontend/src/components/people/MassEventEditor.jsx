import { ActionIcon, Button, FileButton, Group, SegmentedControl, Select, Stack, Table, Text, TextInput } from '@mantine/core';
import { IconDownload, IconTrash, IconUpload } from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import { employees as empApi } from '../../api';
import { people } from '../../api/people';
import { workforce } from '../../api/workforce';
import { listChoices } from '../../lib/careerEvents';
import { fmtAd, todayNpt } from '../../lib/format';
import {
  CATEGORIES,
  addRow,
  batchBody,
  batchForm,
  batchReason,
  canSave,
  canSubmit,
  categoryOf,
  fieldsOf,
  kindsOf,
  rowMessages,
} from '../../lib/massEvents';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { DateField } from '../BsDatePicker';
import { FileUpload } from '../FileUpload';
import { Drawer } from '../Panel';

const EMPLOYMENT = [
  { value: 'regular', label: 'Regular' },
  { value: 'work_based', label: 'Work-based' },
  { value: 'time_based', label: 'Time-based' },
  { value: 'casual', label: 'Casual' },
  { value: 'part_time', label: 'Part-time' },
];
const HEADING = {
  designationId: 'New designation',
  grade: 'New grade',
  employmentType: 'New employment type',
  branchId: 'New branch',
  orgUnitId: 'New department',
  managerId: 'New manager',
  jobLevel: 'New level',
  functionalTitle: 'New functional title',
  workerCategoryId: 'New job status',
  businessUnit: 'New unit',
  workLocation: 'New location',
};
// Typed values and their longest text; a level, unit or location is typed only while its list is empty.
const TYPED = { grade: 40, functionalTitle: 120, jobLevel: 80, businessUnit: 120, workLocation: 120 };

/** One value of a row, as the single event's form asks for it. */
function RowField({ name, value, onChange, options }) {
  const common = { size: 'xs', 'aria-label': HEADING[name], miw: 150 };
  const data = {
    designationId: options.designations,
    employmentType: EMPLOYMENT,
    branchId: options.branches,
    orgUnitId: options.units,
    managerId: options.people,
    workerCategoryId: options.categories,
    jobLevel: options.levels,
    businessUnit: options.businessUnits,
    workLocation: options.locations,
  }[name];
  if (TYPED[name] && !data?.length)
    return <TextInput {...common} maxLength={TYPED[name]} value={value ?? ''} onChange={(e) => onChange(e.currentTarget.value)} />;
  return <Select {...common} searchable clearable data={data ?? []} value={value ?? null} onChange={(v) => onChange(v)} />;
}

/**
 * Employees › Events › Mass event (EV-16), as RigoHR's Mass Events: the category, event, reason and effective date, then
 * the employees row by row (each with the new values, a note and a document) or from the CSV template. Save as draft
 * keeps it under Drafts; Submit sends it for one approval (or applies it when no second HR approval is needed).
 * Open while `opened`; `batchId` opens a saved draft.
 */
export function MassEventEditor({ opened, batchId, makerChecker, onClose, onSaved }) {
  const [f, setF] = useState(() => batchForm(null));
  const [busy, setBusy] = useState(null);
  const [messages, setMessages] = useState({});
  const [problems, setProblems] = useState([]);
  const structure = useQuery(() => people.structure(), [], { enabled: opened });
  const staff = useQuery(() => empApi.list({ status: 'active' }), [], { enabled: opened });
  // The lists the level, status, unit and location events pick from (AD-13), and the catalogue's reasons.
  const levels = useQuery(() => people.listItems('levels'), [], { enabled: opened });
  const businessUnits = useQuery(() => people.listItems('business-units'), [], { enabled: opened });
  const locations = useQuery(() => people.listItems('locations'), [], { enabled: opened });
  const categories = useQuery(() => workforce.categories(), [], { enabled: opened });
  const reasons = useQuery(() => people.eventReasons({ kind: f.kind }), [f.kind], { enabled: opened && !!f.kind });
  const reason = batchReason(f, reasons.data?.reasons);
  useEffect(() => {
    if (!opened) return;
    setMessages({});
    setProblems([]);
    if (!batchId) {
      setF({ ...batchForm(null), effectiveDate: todayNpt() });
      return;
    }
    let live = true;
    people
      .careerBatch(batchId)
      .then((b) => live && setF(batchForm(b)))
      .catch((e) => toast.err(e));
    return () => {
      live = false;
    };
  }, [opened, batchId]);
  const options = useMemo(
    () => ({
      designations: (structure.data?.designations ?? [])
        .filter((d) => d.active)
        .map((d) => ({ value: d.id, label: `${d.name_en}${d.grade ? ` (${d.grade})` : ''}` })),
      branches: (structure.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en })),
      units: (structure.data?.units ?? []).map((u) => ({ value: u.id, label: u.name_en })),
      people: (staff.data?.employees ?? []).map((e) => ({ value: e.id, label: `${e.name_en} (${e.emp_code})` })),
      categories: (categories.data?.categories ?? []).filter((c) => c.active).map((c) => ({ value: c.id, label: c.name_en })),
      levels: listChoices(levels.data?.items),
      businessUnits: listChoices(businessUnits.data?.items),
      locations: listChoices(locations.data?.items),
    }),
    [structure.data, staff.data, categories.data, levels.data, businessUnits.data, locations.data],
  );
  const fields = fieldsOf(f.kind);
  const category = categoryOf(f.kind);
  const setRow = (id, patch) => setF((x) => ({ ...x, rows: x.rows.map((r) => (r.employeeId === id ? { ...r, ...patch } : r)) }));

  /** Save the draft (new or edited); the saved batch comes back. */
  const save = async () => {
    const body = batchBody(f);
    const b = f.id ? await people.saveCareerBatch(f.id, body) : await people.createCareerBatch(body);
    setF(batchForm(b));
    return b;
  };
  const run = async (what, fn) => {
    setBusy(what);
    try {
      await fn();
    } catch (e) {
      if (e?.issues?.length) setMessages(rowMessages(e.issues, f.rows));
      toast.err(e);
    } finally {
      setBusy(null);
    }
  };
  const saveDraft = () =>
    run('draft', async () => {
      await save();
      toast.ok('Saved under Drafts. You can change it until it is submitted.');
      onSaved?.();
    });
  const submit = () =>
    run('submit', async () => {
      setMessages({});
      const b = await save();
      const r = await people.submitCareerBatch(b.id);
      toast.ok(
        r.status === 'pending'
          ? 'Sent for approval. The events are recorded once another HR user approves them.'
          : r.effectiveDate > todayNpt()
            ? `Recorded. They apply automatically on ${fmtAd(r.effectiveDate)}.`
            : 'Recorded and applied.',
      );
      onSaved?.();
    });
  const discard = () =>
    run('discard', async () => {
      await people.cancelCareerBatch(f.id);
      toast.ok('Draft discarded.');
      onSaved?.();
    });
  const upload = (file) =>
    file &&
    run('upload', async () => {
      const text = await file.text();
      const b = f.id ? { id: f.id } : await save();
      const r = await people.uploadCareerBatchRows(b.id, text);
      setF(batchForm(r.batch));
      setProblems(r.problems ?? []);
      toast.ok(`${r.added} ${r.added === 1 ? 'employee' : 'employees'} added from the file.`);
    });

  return (
    <Drawer opened={opened} onClose={onClose} position="right" size="xl" title={f.id ? 'Mass event draft' : 'Mass event'}>
      <Stack gap="md">
        <SegmentedControl
          value={category}
          onChange={(c) => setF({ ...f, kind: kindsOf(c)[0].value })}
          data={CATEGORIES}
          aria-label="Event category"
          style={{ alignSelf: 'flex-start' }}
        />
        <Group grow align="flex-start" wrap="wrap">
          <Select
            label="Event"
            required
            allowDeselect={false}
            data={kindsOf(category)}
            value={f.kind}
            onChange={(v) => v && setF({ ...f, kind: v })}
            miw={200}
          />
          <DateField
            label="Effective from"
            required
            value={f.effectiveDate}
            onChange={(v) => setF({ ...f, effectiveDate: v })}
            {...(f.effectiveDate && f.effectiveDate > todayNpt()
              ? { description: 'A future date is applied automatically on that day.' }
              : {})}
          />
        </Group>
        {reason.options.length ? (
          <Select
            label="Reason"
            required
            searchable
            data={reason.options}
            value={reason.selected}
            onChange={(v) => setF({ ...f, reason: reason.options.find((o) => o.value === v)?.label ?? '' })}
            description="Needed to submit; a draft can be saved without it."
          />
        ) : (
          <TextInput label="Reason" maxLength={500} value={f.reason} onChange={(e) => setF({ ...f, reason: e.currentTarget.value })} />
        )}
        <Group justify="space-between" align="flex-end" wrap="wrap">
          <Select
            label="Add employee"
            placeholder="Search by name or code"
            searchable
            value={null}
            data={options.people.filter((p) => !f.rows.some((r) => r.employeeId === p.value))}
            onChange={(v) => {
              const e = (staff.data?.employees ?? []).find((x) => x.id === v);
              if (e) setF((x) => ({ ...x, rows: addRow(x.rows, { id: e.id, name: e.name_en, code: e.emp_code }) }));
            }}
            nothingFoundMessage="No employee matches that search"
            w={{ base: '100%', xs: 300 }}
          />
          <Group gap="xs">
            <Button
              variant="default"
              leftSection={<IconDownload size={16} stroke={1.6} />}
              onClick={() => void people.careerBatchTemplate(f.kind).catch((e) => toast.err(e))}
            >
              Template
            </Button>
            <FileButton accept=".csv,text/csv" onChange={(file) => void upload(file)}>
              {(props) => (
                <Button
                  {...props}
                  variant="default"
                  loading={busy === 'upload'}
                  disabled={!canSave(f)}
                  leftSection={<IconUpload size={16} stroke={1.6} />}
                >
                  Upload CSV
                </Button>
              )}
            </FileButton>
          </Group>
        </Group>
        {problems.length ? (
          <Stack gap={2} aria-live="polite">
            <Text size="sm" fw={500}>
              Lines not added
            </Text>
            {problems.map((p) => (
              <Text key={p.line} size="xs" c="dimmed">
                Line {p.line}: {p.message}
              </Text>
            ))}
          </Stack>
        ) : null}
        <Table.ScrollContainer minWidth={640}>
          <Table verticalSpacing="xs" fz="sm" aria-label="Employees in this mass event">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Employee</Table.Th>
                {fields.map((k) => (
                  <Table.Th key={k}>{HEADING[k]}</Table.Th>
                ))}
                <Table.Th>Note</Table.Th>
                <Table.Th>Document</Table.Th>
                <Table.Th aria-label="Remove" />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {f.rows.length ? (
                f.rows.map((r) => (
                  <Table.Tr key={r.employeeId}>
                    <Table.Td>
                      <Text size="sm" fw={500}>
                        {r.name}
                      </Text>
                      <Text size="xs" c="dimmed">
                        {r.code}
                      </Text>
                      {messages[r.employeeId] ? (
                        <Text size="xs" c="var(--mantine-color-error)" role="alert">
                          {messages[r.employeeId]}
                        </Text>
                      ) : null}
                    </Table.Td>
                    {fields.map((k) => (
                      <Table.Td key={k}>
                        <RowField
                          name={k}
                          value={r.details[k]}
                          options={{ ...options, people: options.people.filter((p) => p.value !== r.employeeId) }}
                          onChange={(v) => setRow(r.employeeId, { details: { ...r.details, [k]: v } })}
                        />
                      </Table.Td>
                    ))}
                    <Table.Td>
                      <TextInput
                        size="xs"
                        aria-label={`Note for ${r.name}`}
                        maxLength={1000}
                        value={r.note}
                        onChange={(e) => setRow(r.employeeId, { note: e.currentTarget.value })}
                        miw={140}
                      />
                    </Table.Td>
                    <Table.Td>
                      <FileUpload
                        purpose="career_event"
                        label="Attach"
                        value={r.file}
                        onChange={(file) => setRow(r.employeeId, { file })}
                      />
                    </Table.Td>
                    <Table.Td>
                      <ActionIcon
                        variant="subtle"
                        color="gray"
                        aria-label={`Remove ${r.name}`}
                        onClick={() => setF((x) => ({ ...x, rows: x.rows.filter((y) => y.employeeId !== r.employeeId) }))}
                      >
                        <IconTrash size={16} stroke={1.6} />
                      </ActionIcon>
                    </Table.Td>
                  </Table.Tr>
                ))
              ) : (
                <Table.Tr>
                  <Table.Td colSpan={fields.length + 4}>
                    <Text size="sm" c="dimmed" ta="center" py="md">
                      Add employees one by one, or upload the template filled in.
                    </Text>
                  </Table.Td>
                </Table.Tr>
              )}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
        <Group justify="space-between" mt="sm" wrap="wrap">
          {f.id ? (
            <Button variant="subtle" color="gray" onClick={() => void discard()} loading={busy === 'discard'}>
              Discard draft
            </Button>
          ) : (
            <span />
          )}
          <Group gap="xs">
            <Button variant="default" onClick={() => void saveDraft()} loading={busy === 'draft'} disabled={!canSave(f)}>
              Save as draft
            </Button>
            <Button onClick={() => void submit()} loading={busy === 'submit'} disabled={!canSubmit(f, reason)}>
              {makerChecker === false ? 'Submit and apply' : 'Submit for approval'}
            </Button>
          </Group>
        </Group>
      </Stack>
    </Drawer>
  );
}
