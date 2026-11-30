import { Button, Divider, Group, MultiSelect, Paper, Select, SimpleGrid, Stack, Switch, Text, TextInput } from '@mantine/core';
import { IconDoorExit, IconLock, IconTimelineEvent } from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import { settings as settingsApi, shifts as shiftApi } from '../api';
import { people } from '../api/people';
import { createBody, editBody, offDays, toForm } from '../lib/employeeForm';
import { fmtAd } from '../lib/format';
import { PROBATION_HINT } from '../lib/labour';
import { REMOTE_AREA_CLASSES, remoteAreaName } from '../lib/remoteArea';
import { toast } from '../lib/toast';
import { DateField } from './BsDatePicker';
import { EmployeePicker } from './EmployeePicker';
import { Field } from './Kpi';
import { FormError, FormShell, UnsavedChangesGuard, useFormFeedback } from './form';

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const DOW = [
  ['0', 'Sunday'],
  ['1', 'Monday'],
  ['2', 'Tuesday'],
  ['3', 'Wednesday'],
  ['4', 'Thursday'],
  ['5', 'Friday'],
  ['6', 'Saturday'],
];
const FISCAL_MONTHS = [
  'Baishakh',
  'Jestha',
  'Ashadh',
  'Shrawan',
  'Bhadra',
  'Ashwin',
  'Kartik',
  'Mangsir',
  'Poush',
  'Magh',
  'Falgun',
  'Chaitra',
];

const EMPLOYMENT_TYPES = [
  { value: 'regular', label: 'Regular' },
  { value: 'work_based', label: 'Work-based' },
  { value: 'time_based', label: 'Time-based' },
  { value: 'casual', label: 'Casual (up to 7 days a month)' },
  { value: 'part_time', label: 'Part-time (under 35 h a week)' },
];
const NEW_EMPLOYEE = { regime: 'ssf', otEligible: true, weeklyOffDays: [6], employmentType: 'regular', isResident: true };

function Section({ title, hint, children }) {
  return (
    <Stack gap="sm">
      <div>
        <Text fw={600} size="sm">
          {title}
        </Text>
        {hint ? (
          <Text size="xs" c="dimmed">
            {hint}
          </Text>
        ) : null}
      </div>
      <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="md" verticalSpacing="sm">
        {children}
      </SimpleGrid>
    </Stack>
  );
}

/**
 * Employee master form. PAN and bank account are write-only here; HR reveals them from the profile when needed.
 * Adding someone sets their job, branch, department and manager. On an edit those, and the exit date, are shown
 * read-only: they change through career events and Exits (`onRecordJobChange`, `onRecordExit`), which keep them
 * effective-dated and, with maker-checker on, approved by a second HR user. An edit sends only what changed.
 */
export function EmployeeForm({
  initial,
  onSubmit,
  busy,
  submitLabel = 'Save changes',
  onRecordJobChange,
  onRecordExit,
  centerSubmit = false,
}) {
  const base = useMemo(() => (initial ? toForm(initial) : null), [initial]);
  const [d, setD] = useState(() => base ?? NEW_EMPLOYEE);
  const [branches, setBranches] = useState([]);
  const [shifts, setShifts] = useState([]);
  const [units, setUnits] = useState([]);
  useEffect(() => {
    settingsApi
      .branches()
      .then((r) => setBranches(r.branches.map((b) => ({ value: b.id, label: `${b.name_en} (${b.code})` }))))
      .catch(() => undefined);
    shiftApi
      .list()
      .then((r) => setShifts(r.shifts.map((s) => ({ value: s.id, label: `${s.code}, ${s.start.slice(0, 5)} to ${s.end.slice(0, 5)}` }))))
      .catch(() => undefined);
    if (!initial)
      people
        .structure()
        .then((r) => setUnits(r.units.map((u) => ({ value: u.id, label: u.kind === 'team' ? `${u.name_en} (team)` : u.name_en }))))
        .catch(() => undefined);
  }, [initial]);
  useEffect(() => {
    setD(base ?? NEW_EMPLOYEE);
  }, [base]);
  const fb = useFormFeedback();
  const s = (k) => (v) => {
    setD((p) => ({ ...p, [k]: v }));
    fb.clear(k);
  };
  const str = (k) => d[k] ?? '';
  const dirty = JSON.stringify(d) !== JSON.stringify(base ?? NEW_EMPLOYEE);
  // The form's own checks (UX-005); the server's (a code already in use, a bad PAN) come back to the same fields.
  const validate = () => ({
    nameEn: str('nameEn').trim() ? null : 'Enter the full name',
    empCode: str('empCode').trim() ? null : 'Enter the employee code',
    email: !str('email').trim() || EMAIL.test(str('email').trim()) ? null : 'Enter an email address such as name@example.com',
  });
  const submit = async () => {
    if (!initial) {
      await onSubmit(createBody(d));
      return;
    }
    const body = editBody(base, d);
    if (!Object.keys(body).length) {
      toast.ok('Nothing to save: no field was changed.');
      return;
    }
    await onSubmit(body);
  };
  const employment = EMPLOYMENT_TYPES.find((t) => t.value === initial?.employment_type)?.label ?? initial?.employment_type ?? '—';
  return (
    <FormShell feedback={fb} validate={validate} onSubmit={submit} gap="lg" className="hj-fields-aligned" aria-label={submitLabel}>
      <UnsavedChangesGuard when={dirty && !fb.submitting} message="The employee details you entered have not been saved." />
      <Section title="Personal details">
        <TextInput
          label="Full name"
          required
          value={str('nameEn')}
          error={fb.errors.nameEn}
          onChange={(e) => s('nameEn')(e.currentTarget.value)}
        />
        <TextInput
          label="Name in Nepali"
          description="As on the citizenship certificate. Used on Nepali letters."
          lang="ne"
          value={str('nameNe')}
          error={fb.errors.nameNe}
          onChange={(e) => s('nameNe')(e.currentTarget.value)}
          maxLength={120}
        />
        <TextInput
          label="Employee code"
          required
          description="Must match the code on the attendance terminal."
          value={str('empCode')}
          error={fb.errors.empCode}
          onChange={(e) => s('empCode')(e.currentTarget.value)}
        />
        <TextInput
          label="Second employee number"
          description="Another number the person is known by, e.g. from a group or earlier HR system."
          value={str('altCode')}
          error={fb.errors.altCode}
          onChange={(e) => s('altCode')(e.currentTarget.value)}
          maxLength={32}
        />
        <TextInput
          label="Email"
          type="email"
          value={str('email')}
          error={fb.errors.email}
          onChange={(e) => s('email')(e.currentTarget.value)}
        />
        <TextInput label="Phone" value={str('phone')} error={fb.errors.phone} onChange={(e) => s('phone')(e.currentTarget.value)} />
        <Select
          label="Gender"
          value={d.gender ?? null}
          error={fb.errors.gender}
          onChange={s('gender')}
          data={[
            { value: 'male', label: 'Male' },
            { value: 'female', label: 'Female' },
            { value: 'other', label: 'Other' },
          ]}
          clearable
        />
        <DateField label="Date of birth" value={d.dob ?? null} error={fb.errors.dob} onChange={s('dob')} />
        <Select
          label="Marital status"
          description="Sets the income tax slab."
          value={d.maritalStatus ?? null}
          error={fb.errors.maritalStatus}
          onChange={s('maritalStatus')}
          data={[
            { value: 'single', label: 'Single' },
            { value: 'couple', label: 'Couple' },
          ]}
          clearable
        />
      </Section>
      <Divider />
      {initial ? (
        <Stack gap="sm">
          <Section title="Job">
            <DateField label="Join date" value={d.joinDate ?? null} error={fb.errors.joinDate} onChange={s('joinDate')} />
            <DateField
              label="Probation ends"
              description={PROBATION_HINT}
              value={d.probationEnd ?? null}
              error={fb.errors.probationEnd}
              onChange={s('probationEnd')}
            />
          </Section>
          <Paper withBorder p="sm">
            <Stack gap="sm">
              <Text size="xs" c="dimmed">
                Job, placement and leaving are recorded as dated events in the career history (with a second HR approval when that safeguard
                is on), so the history and payroll stay correct.
              </Text>
              <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="md" verticalSpacing="sm">
                <Field label="Designation">{initial.designation || '—'}</Field>
                <Field label="Grade">{initial.grade || '—'}</Field>
                <Field label="Employment type">{employment}</Field>
                <Field label="Branch">{initial.branch_name ?? '—'}</Field>
                <Field label="Department">{initial.org_unit_name ?? '—'}</Field>
                <Field label="Reports to">{initial.manager_name ?? '—'}</Field>
                <Field label="Exit date">{initial.exit_date ? fmtAd(initial.exit_date) : '—'}</Field>
              </SimpleGrid>
              <Group gap="xs">
                {onRecordJobChange ? (
                  <Button
                    size="xs"
                    variant="default"
                    leftSection={<IconTimelineEvent size={14} stroke={1.6} />}
                    onClick={onRecordJobChange}
                  >
                    Record a job change
                  </Button>
                ) : null}
                {onRecordExit ? (
                  <Button size="xs" variant="default" leftSection={<IconDoorExit size={14} stroke={1.6} />} onClick={onRecordExit}>
                    Record an exit
                  </Button>
                ) : null}
              </Group>
            </Stack>
          </Paper>
        </Stack>
      ) : (
        <Section title="Job">
          <TextInput
            label="Designation"
            value={str('designation')}
            error={fb.errors.designation}
            onChange={(e) => s('designation')(e.currentTarget.value)}
          />
          <TextInput label="Grade" value={str('grade')} error={fb.errors.grade} onChange={(e) => s('grade')(e.currentTarget.value)} />
          <DateField label="Join date" value={d.joinDate ?? null} error={fb.errors.joinDate} onChange={s('joinDate')} />
          <DateField
            label="Probation ends"
            description={PROBATION_HINT}
            value={d.probationEnd ?? null}
            error={fb.errors.probationEnd}
            onChange={s('probationEnd')}
          />
          <Select
            label="Employment type"
            value={d.employmentType ?? 'regular'}
            onChange={s('employmentType')}
            allowDeselect={false}
            data={EMPLOYMENT_TYPES}
          />
          <Select label="Branch" value={d.branchId ?? null} error={fb.errors.branchId} onChange={s('branchId')} data={branches} clearable />
          <Select
            label="Department"
            value={d.orgUnitId ?? null}
            error={fb.errors.orgUnitId}
            onChange={s('orgUnitId')}
            data={units}
            clearable
            searchable
            nothingFoundMessage="No department or team by that name"
          />
          <EmployeePicker label="Reports to" value={d.managerId ?? null} error={fb.errors.managerId} onChange={(v) => s('managerId')(v)} />
        </Section>
      )}
      <Divider />
      <Section title="Level and group structure" hint="Optional. For groups that track people by business unit, cluster or location.">
        <TextInput
          label="Level"
          value={str('jobLevel')}
          error={fb.errors.jobLevel}
          onChange={(e) => s('jobLevel')(e.currentTarget.value)}
          maxLength={60}
        />
        <DateField label="Level since" value={d.jobLevelSince ?? null} error={fb.errors.jobLevelSince} onChange={s('jobLevelSince')} />
        <TextInput
          label="Functional title"
          description="The role as people know it, when it differs from the designation."
          value={str('functionalTitle')}
          error={fb.errors.functionalTitle}
          onChange={(e) => s('functionalTitle')(e.currentTarget.value)}
          maxLength={120}
        />
        <TextInput
          label="Business unit"
          value={str('businessUnit')}
          error={fb.errors.businessUnit}
          onChange={(e) => s('businessUnit')(e.currentTarget.value)}
          maxLength={80}
        />
        <TextInput
          label="Cluster"
          value={str('cluster')}
          error={fb.errors.cluster}
          onChange={(e) => s('cluster')(e.currentTarget.value)}
          maxLength={80}
        />
        <TextInput
          label="Work location"
          description="Where they work day to day, e.g. Head Office."
          value={str('workLocation')}
          error={fb.errors.workLocation}
          onChange={(e) => s('workLocation')(e.currentTarget.value)}
          maxLength={120}
        />
      </Section>
      <Divider />
      <Section title="Schedule">
        <Select label="Shift" value={d.shiftId ?? null} error={fb.errors.shiftId} onChange={s('shiftId')} data={shifts} clearable />
        <MultiSelect
          label="Weekly off days"
          value={(d.weeklyOffDays ?? [6]).map(String)}
          onChange={(v) => s('weeklyOffDays')(offDays(v))}
          data={DOW.map(([v, l]) => ({ value: v, label: l }))}
        />
        <Switch
          label="Can work from home"
          description="Lets them clock in from anywhere without giving a reason. Their home clock-ins are tagged Remote."
          checked={!!d.workFromHome}
          onChange={(e) => s('workFromHome')(e.currentTarget.checked)}
        />
        <Switch
          label="Eligible for overtime"
          description="Labour Act Sec 31. Excluding someone needs a documented Sec 31(2) basis."
          checked={!!d.otEligible}
          onChange={(e) => s('otEligible')(e.currentTarget.checked)}
        />
      </Section>
      <Divider />
      <Section title="Tax and social security">
        <Select
          label="Retirement scheme"
          description="SSF: 11% employee, 20% employer."
          value={d.regime ?? 'ssf'}
          onChange={s('regime')}
          allowDeselect={false}
          data={[
            { value: 'ssf', label: 'SSF' },
            { value: 'pf', label: 'PF and gratuity' },
            { value: 'none', label: 'None' },
          ]}
        />
        <TextInput label="SSF ID" value={str('ssfId')} error={fb.errors.ssfId} onChange={(e) => s('ssfId')(e.currentTarget.value)} />
        <TextInput label="PF ID" value={str('pfId')} error={fb.errors.pfId} onChange={(e) => s('pfId')(e.currentTarget.value)} />
        <TextInput label="CIT ID" value={str('citId')} error={fb.errors.citId} onChange={(e) => s('citId')(e.currentTarget.value)} />
        <TextInput
          label="PAN"
          description={initial?.has_pan ? 'A PAN is on file. Enter a new one to replace it.' : '9 digits.'}
          value={str('pan')}
          error={fb.errors.pan}
          onChange={(e) => s('pan')(e.currentTarget.value)}
          placeholder="•••••••••"
          inputMode="numeric"
        />
        <Select
          label="Remote area class"
          description={
            initial?.site_remote_area_class
              ? `${remoteAreaName(initial.site_remote_area_class)} from the work site. Payroll uses the site's class for the days there.`
              : undefined
          }
          value={d.remoteAreaClass ?? null}
          error={fb.errors.remoteAreaClass}
          onChange={s('remoteAreaClass')}
          data={REMOTE_AREA_CLASSES.map((c) => ({ value: c.value, label: `Class ${c.label}` }))}
          clearable
        />
        <Select
          label="Festival allowance month"
          description="Defaults to Ashwin (Dashain). The employee may choose another month."
          value={d.festivalMonth ? String(d.festivalMonth) : null}
          onChange={(v) => s('festivalMonth')(v ? Number(v) : null)}
          data={FISCAL_MONTHS.map((m, i) => ({ value: String(i + 1), label: m }))}
          clearable
        />
        <Stack gap="sm" justify="center">
          <Switch label="Resident for tax" checked={d.isResident !== false} onChange={(e) => s('isResident')(e.currentTarget.checked)} />
          <Switch
            label="Has a disability"
            description="Adds the extra tax deduction."
            checked={!!d.disability}
            onChange={(e) => s('disability')(e.currentTarget.checked)}
          />
        </Stack>
      </Section>
      <Divider />
      <Section title="Bank">
        <Select
          label="Bank"
          value={d.bankCode ?? null}
          error={fb.errors.bankCode}
          onChange={s('bankCode')}
          data={['NMB', 'NABIL', 'NIC_ASIA', 'EVEREST', 'PRABHU', 'GLOBAL_IME', 'OTHER'].map((b) => ({
            value: b,
            label: b === 'OTHER' ? 'Other' : b.replace('_', ' '),
          }))}
          clearable
        />
        <TextInput
          label="Bank branch"
          value={str('bankBranch')}
          error={fb.errors.bankBranch}
          onChange={(e) => s('bankBranch')(e.currentTarget.value)}
        />
        <TextInput
          label="Account number"
          description={
            initial?.bank_account_last4
              ? `Account ending ${initial.bank_account_last4} is on file. Enter a new one to replace it.`
              : undefined
          }
          value={str('bankAccount')}
          error={fb.errors.bankAccount}
          onChange={(e) => s('bankAccount')(e.currentTarget.value)}
          placeholder="••••••••••"
        />
      </Section>
      {centerSubmit ? (
        <Stack gap="md" align="center" mt="xs">
          <Group gap={6} wrap="nowrap" justify="center">
            <IconLock size={14} stroke={1.6} color="var(--hj-muted)" />
            <Text size="xs" c="dimmed" ta="center">
              PAN and bank account are encrypted. Every reveal is logged.
            </Text>
          </Group>
          <FormError feedback={fb} />
          <Button type="submit" size="md" miw={260} loading={(busy ?? false) || fb.submitting}>
            {submitLabel}
          </Button>
        </Stack>
      ) : (
        <Group justify="space-between" wrap="wrap" gap="sm">
          <Group gap={6} wrap="nowrap">
            <IconLock size={14} stroke={1.6} color="var(--hj-muted)" />
            <Text size="xs" c="dimmed">
              PAN and bank account are encrypted. Every reveal is logged.
            </Text>
          </Group>
          <Button type="submit" loading={(busy ?? false) || fb.submitting}>
            {submitLabel}
          </Button>
        </Group>
      )}
      {centerSubmit ? null : <FormError feedback={fb} />}
    </FormShell>
  );
}
