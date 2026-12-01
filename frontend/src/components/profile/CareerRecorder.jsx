import { Button, Group, NumberInput, Select, Stack, Textarea, TextInput } from '@mantine/core';
import { useEffect, useState } from 'react';
import { people } from '../../api/people';
import { workforce } from '../../api/workforce';
import { approvalTypeFor, CHANGE_FIELDS, eventReady, listChoices, reasonField } from '../../lib/careerEvents';
import { categoryOfKind, EVENT_CATEGORIES, kindsIn } from '../../lib/eventsHistory';
import { useFeatures } from '../../lib/features';
import { fmtAd, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { ApprovalChainPreview } from '../ApprovalChainPreview';
import { DateField } from '../BsDatePicker';
import { EmployeePicker } from '../EmployeePicker';
import { FileUpload } from '../FileUpload';
import { Drawer } from '../Panel';

// The choices, hints and requests of the career history's recorder, which this replaced.
const KINDS = [
  { value: 'promotion', label: 'Promotion', hint: 'New designation and/or grade.' },
  { value: 'confirmation', label: 'Confirmation', hint: 'Probation completed; employment confirmed.' },
  { value: 'transfer', label: 'Transfer', hint: 'Move to another branch or department.' },
  { value: 'designation_change', label: 'Designation change', hint: 'Change of title without a promotion.' },
  { value: 'grade_change', label: 'Grade change', hint: 'Change of grade only.' },
  { value: 'manager_change', label: 'Manager change', hint: 'Report to someone else.' },
  { value: 'employment_type_change', label: 'Employment type change', hint: 'E.g. from contract to regular.' },
  { value: 'level_change', label: 'Level change', hint: 'Move to another level.' },
  { value: 'functional_title_change', label: 'Functional title change', hint: 'A new functional title; the job title stays.' },
  { value: 'status_change', label: 'Status change', hint: 'A new job status, e.g. from contract to permanent.' },
  { value: 'unit_transfer', label: 'Unit transfer', hint: 'Move to another unit.' },
  { value: 'location_transfer', label: 'Location transfer', hint: 'Move to another work location.' },
  {
    value: 'salary_revision',
    label: 'Salary revision note',
    hint: 'A record for the timeline. Update the amounts under Payroll, Employee salaries.',
  },
  { value: 'separation', label: 'Separation', hint: 'The person leaves on the last working day. Sign-in stops the day after.' },
  { value: 'rehire', label: 'Rejoined', hint: 'Bring back someone who had left.' },
  { value: 'note', label: 'Note', hint: 'Anything else worth keeping on the timeline.' },
];
const EMPLOYMENT = [
  { value: 'regular', label: 'Regular' },
  { value: 'work_based', label: 'Work-based' },
  { value: 'time_based', label: 'Time-based' },
  { value: 'casual', label: 'Casual' },
  { value: 'part_time', label: 'Part-time' },
];
const SEPARATION = [
  { value: 'resignation', label: 'Resignation' },
  { value: 'termination', label: 'Termination' },
  { value: 'retirement', label: 'Retirement' },
  { value: 'contract_end', label: 'End of contract' },
  { value: 'death', label: 'Death' },
  { value: 'other', label: 'Other' },
];

/**
 * The one value of a level, functional title, status, unit or location change (AD-13): picked from its list under
 * Org structure, or typed while that list is empty; the job status is a worker category.
 */
function ChangeField({ kind, value, onChange }) {
  const field = CHANGE_FIELDS[kind];
  const list = useQuery(() => people.listItems(field.list), [field.list], { enabled: !!field.list });
  const categories = useQuery(() => workforce.categories(), [], { enabled: field.key === 'workerCategoryId' });
  if (field.key === 'workerCategoryId') {
    return (
      <Select
        label={field.label}
        required
        searchable
        data={(categories.data?.categories ?? []).filter((c) => c.active).map((c) => ({ value: c.id, label: c.name_en }))}
        value={value ?? null}
        onChange={onChange}
        nothingFoundMessage="Add job statuses under Workforce setup"
      />
    );
  }
  const choices = field.list ? listChoices(list.data?.items) : [];
  if (choices.length) {
    return <Select label={field.label} required searchable data={choices} value={value ?? null} onChange={onChange} />;
  }
  return (
    <TextInput
      label={field.label}
      required
      maxLength={field.key === 'jobLevel' ? 80 : 120}
      value={value ?? ''}
      onChange={(e) => onChange(e.currentTarget.value)}
    />
  );
}

/**
 * HR's form for a career change (promotion, transfer, confirmation, separation...), effective from a date: a date
 * ahead is scheduled and applied on that day. Open while `kind` is set (the kind to start on); `onSaved` runs after the
 * server accepts it, `onClose` when the form should close. Without `employeeId` it starts with an employee picker (the
 * events register, EV-9). The document and the approval chain are RigoHR's New Event "Upload document" and "Approval".
 */
export function CareerRecorder({ employeeId, kind, onClose, onSaved }) {
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const structure = useQuery(() => people.structure(), [], { enabled: !!kind });
  const policy = useQuery(() => people.policy(), [], { enabled: !!kind });
  const exitsOn = useFeatures().on('lifecycle');
  const today = todayNpt();
  useEffect(() => {
    setForm(kind ? { kind, effectiveDate: todayNpt(), details: {}, note: '', employeeId: employeeId ?? null, file: null } : null);
  }, [kind, employeeId]);
  const who = employeeId ?? form?.employeeId;
  const setD = (k, v) => setForm((f) => f && { ...f, details: { ...f.details, [k]: v === null || v === '' ? undefined : v } });

  const k = form?.kind;
  // The reasons the catalogue offers for this event (AD-13): with any, one must be chosen (CH-6); without, it is typed.
  const reasons = useQuery(() => people.eventReasons({ kind: k }), [k], { enabled: !!k });
  const reason = reasonField(k, reasons.data?.reasons);
  const save = async () => {
    if (!eventReady(form, who, reason)) return;
    setBusy(true);
    try {
      const details = Object.fromEntries(Object.entries(form.details).filter(([, v]) => v !== undefined));
      const r = await people.recordCareer(who, {
        kind: form.kind,
        effectiveDate: form.effectiveDate,
        details,
        ...(form.note.trim() ? { note: form.note.trim() } : {}),
        ...(form.file && !asExit ? { fileId: form.file.id } : {}),
      });
      // A separation with the lifecycle module on is an exit with clearance ({exitId}); the rest are career events.
      toast.ok(
        r.pending
          ? 'Sent for a second HR approval. It is recorded once another HR user approves it.'
          : r.exitId
            ? 'Exit recorded and clearance started under Employees, Exits.'
            : r.event?.status === 'scheduled'
              ? `Scheduled for ${fmtAd(form.effectiveDate)}. It applies automatically on that day.`
              : 'Recorded and applied.',
      );
      onSaved?.(r);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  // A separation with the lifecycle module on is an exit, which takes no document here.
  const asExit = k === 'separation' && exitsOn;
  const chain = form ? approvalTypeFor(k, form.details, policy.data?.policy?.makerChecker) : null;
  const designations = (structure.data?.designations ?? [])
    .filter((d) => d.active)
    .map((d) => ({ value: d.id, label: `${d.name_en}${d.grade ? ` (${d.grade})` : ''}` }));
  return (
    <Drawer opened={!!form} onClose={onClose} position="right" size="md" title="Record a career change">
      {form ? (
        <Stack gap="md">
          {employeeId ? null : (
            <EmployeePicker label="Employee" required value={form.employeeId} onChange={(v) => setForm({ ...form, employeeId: v })} />
          )}
          <Select
            label="Category"
            data={EVENT_CATEGORIES.map((c) => ({ value: c.value, label: c.label }))}
            value={categoryOfKind(form.kind)}
            allowDeselect={false}
            onChange={(v) => setForm({ ...form, kind: kindsIn(v, KINDS)[0]?.value ?? 'note', details: {} })}
          />
          <Select
            label="Event"
            data={kindsIn(categoryOfKind(form.kind), KINDS)}
            value={form.kind}
            allowDeselect={false}
            onChange={(v) => setForm({ ...form, kind: v ?? 'note', details: {} })}
            description={
              form.kind === 'separation' && exitsOn
                ? 'Starts the exit and its clearance checklist under Employees, Exits. Sign-in stops the day after the last working day.'
                : KINDS.find((x) => x.value === form.kind)?.hint
            }
          />
          <DateField
            label={k === 'separation' ? 'Last working day' : 'Effective from'}
            required
            value={form.effectiveDate}
            onChange={(v) => setForm({ ...form, effectiveDate: v })}
            {...(form.effectiveDate && form.effectiveDate > today
              ? { description: 'A future date is scheduled and applied automatically on that day.' }
              : {})}
          />
          {k === 'promotion' || k === 'designation_change' ? (
            <Select
              label="New designation"
              searchable
              clearable
              data={designations}
              value={form.details.designationId ?? null}
              onChange={(v) => setD('designationId', v)}
              nothingFoundMessage="Add designations under Employees, Org structure"
            />
          ) : null}
          {k === 'promotion' || k === 'grade_change' ? (
            <TextInput
              label="New grade"
              description={k === 'promotion' ? 'Leave blank to use the designation’s grade.' : undefined}
              value={form.details.grade ?? ''}
              onChange={(e) => setD('grade', e.currentTarget.value)}
            />
          ) : null}
          {k === 'transfer' ? (
            <>
              <Select
                label="New branch"
                clearable
                data={(structure.data?.branches ?? []).map((b) => ({ value: b.id, label: b.name_en }))}
                value={form.details.branchId ?? null}
                onChange={(v) => setD('branchId', v)}
              />
              <Select
                label="New department or team"
                clearable
                searchable
                data={(structure.data?.units ?? []).map((u) => ({ value: u.id, label: u.name_en }))}
                value={form.details.orgUnitId ?? null}
                onChange={(v) => setD('orgUnitId', v)}
              />
            </>
          ) : null}
          {k === 'manager_change' || k === 'transfer' ? (
            <EmployeePicker
              label={k === 'transfer' ? 'New manager (optional)' : 'New manager'}
              value={form.details.managerId ?? null}
              onChange={(v) =>
                setForm({ ...form, details: { ...form.details, managerId: v ?? (k === 'manager_change' ? null : undefined) } })
              }
            />
          ) : null}
          {k === 'employment_type_change' ? (
            <Select
              label="New employment type"
              data={EMPLOYMENT}
              value={form.details.employmentType ?? null}
              onChange={(v) => setD('employmentType', v)}
            />
          ) : null}
          {CHANGE_FIELDS[k] ? (
            <ChangeField kind={k} value={form.details[CHANGE_FIELDS[k].key]} onChange={(v) => setD(CHANGE_FIELDS[k].key, v)} />
          ) : null}
          {k === 'salary_revision' ? (
            <NumberInput
              label="Change (%)"
              description="Optional, for the record."
              value={form.details.revisionPercent ?? ''}
              onChange={(v) => setD('revisionPercent', v === '' ? undefined : Number(v))}
              decimalScale={2}
            />
          ) : null}
          {k === 'separation' ? (
            <Select
              label="Type of separation"
              required
              data={SEPARATION}
              value={form.details.separationType ?? null}
              onChange={(v) => setD('separationType', v)}
            />
          ) : null}
          {reason.mode === 'select' ? (
            <Select
              label="Reason"
              required
              searchable
              data={reason.options}
              value={form.details.reasonId ?? null}
              onChange={(v) => setD('reasonId', v)}
            />
          ) : reason.mode === 'text' ? (
            <TextInput
              label="Reason"
              value={form.details.reason ?? ''}
              onChange={(e) => setD('reason', e.currentTarget.value)}
              maxLength={500}
            />
          ) : null}
          <Textarea
            label="Note"
            autosize
            minRows={2}
            maxLength={1000}
            value={form.note}
            onChange={(e) => setForm({ ...form, note: e.currentTarget.value })}
          />
          {asExit ? null : (
            <FileUpload
              purpose="career_event"
              label="Upload document"
              value={form.file}
              onChange={(f) => setForm((x) => x && { ...x, file: f })}
            />
          )}
          {who && chain ? <ApprovalChainPreview objectType={chain} employeeId={who} /> : null}
          <Group justify="flex-end" mt="sm">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button onClick={save} loading={busy} disabled={!eventReady(form, who, reason)}>
              {chain ? 'Create and send' : 'Save'}
            </Button>
          </Group>
        </Stack>
      ) : null}
    </Drawer>
  );
}
