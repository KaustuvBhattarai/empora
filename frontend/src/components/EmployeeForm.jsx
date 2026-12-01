import {
  Button,
  Divider,
  Group,
  MultiSelect,
  NativeSelect,
  Paper,
  Radio,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  TextInput,
} from '@mantine/core';
import { IconDoorExit, IconLock, IconTimelineEvent } from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import { employees, settings as settingsApi, shifts as shiftApi } from '../api';
import { people } from '../api/people';
import { workforce } from '../api/workforce';
import {
  HIRING_METHODS,
  PHONE_CODES,
  createBody,
  editBody,
  joinPhone,
  missingOnCreate,
  offDays,
  splitPhone,
  toForm,
  unitsForBranch,
} from '../lib/employeeForm';
import { fmtAd } from '../lib/format';
import { levelOutsideTitle, titleLevelNames } from '../lib/jobArchitecture';
import { useQuery } from '../lib/useQuery';
import { PROBATION_HINT } from '../lib/labour';
import { CIVIL_STATUS, TAX_STATUS, suggestedTax } from '../lib/personalInfo';
import { REMOTE_AREA_CLASSES, remoteAreaName } from '../lib/remoteArea';
import { toast } from '../lib/toast';
import { DateField } from './BsDatePicker';
import { EmployeePicker } from './EmployeePicker';
import { FileUpload } from './FileUpload';
import { Field } from './Kpi';
import { FormError, FormShell, UnsavedChangesGuard, useFormFeedback } from './form';
import { ListSelect } from './people/ManagedLists';

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const BANKS = ['NMB', 'NABIL', 'NIC_ASIA', 'EVEREST', 'PRABHU', 'GLOBAL_IME', 'OTHER'];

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
const PAY_MODES = [
  { value: 'bank', label: 'Bank deposit' },
  { value: 'cash', label: 'Cash' },
];
const PHOTO_TYPES = 'image/png,image/jpeg,image/webp';

/** A phone number with its country code, Nepal's (+977) unless another is chosen, stored as "+977 9841000001". */
function PhoneField({ label, value, onChange, error, description }) {
  const parts = splitPhone(value);
  const [code, setCode] = useState(parts.code);
  return (
    <TextInput
      label={label}
      description={description}
      error={error}
      value={parts.number}
      inputMode="tel"
      onChange={(e) => onChange(joinPhone(code, e.currentTarget.value))}
      leftSectionWidth={78}
      leftSectionPointerEvents="all"
      leftSection={
        <NativeSelect
          variant="unstyled"
          size="xs"
          data={PHONE_CODES}
          value={code}
          aria-label={`${label}: country code`}
          onChange={(e) => {
            setCode(e.currentTarget.value);
            onChange(joinPhone(e.currentTarget.value, parts.number));
          }}
        />
      }
    />
  );
}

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
  const [categories, setCategories] = useState([]);
  // The code the company's numbering offers for a new employee (AD-26); HR can type another.
  const [suggestedCode, setSuggestedCode] = useState('');
  useEffect(() => {
    if (initial) return;
    employees
      .nextCode()
      .then((r) => {
        if (!r.code) return;
        setSuggestedCode(r.code);
        setD((p) => (p.empCode ? p : { ...p, empCode: r.code }));
      })
      .catch(() => undefined);
  }, [initial]);
  // The job titles with their levels (AD-11): a person's level is offered from their title's levels, with a warning.
  const [titles, setTitles] = useState([]);
  const levels = useQuery(() => people.listItems('levels'), []);
  useEffect(() => {
    settingsApi
      .branches()
      .then((r) => setBranches(r.branches.map((b) => ({ value: b.id, label: `${b.name_en} (${b.code})` }))))
      .catch(() => undefined);
    shiftApi
      .list()
      .then((r) => setShifts(r.shifts.map((s) => ({ value: s.id, label: `${s.code}, ${s.start.slice(0, 5)} to ${s.end.slice(0, 5)}` }))))
      .catch(() => undefined);
    people
      .structure()
      .then((r) => {
        setTitles(r.designations ?? []);
        if (!initial)
          setUnits(
            r.units.map((u) => ({
              value: u.id,
              label: u.kind === 'team' ? `${u.name_en} (team)` : u.name_en,
              branchId: u.branch_id ?? null,
            })),
          );
      })
      .catch(() => undefined);
    if (!initial) {
      workforce
        .categories()
        .then((r) => setCategories(r.categories.filter((c) => c.active !== false).map((c) => ({ value: c.id, label: c.name_en }))))
        .catch(() => undefined);
    }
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
  const titleName = d.designation || initial?.designation || '';
  const titleLevels = titleLevelNames(titles, levels.data?.items, titleName);
  const dirty = JSON.stringify(d) !== JSON.stringify(base ?? { ...NEW_EMPLOYEE, empCode: suggestedCode || NEW_EMPLOYEE.empCode });
  // The form's own checks (UX-005); the server's (a code already in use, a bad PAN) come back to the same fields.
  const validate = () => ({
    nameEn: str('nameEn').trim() ? null : 'Enter the full name',
    empCode: str('empCode').trim() ? null : 'Enter the employee code',
    email: !str('email').trim() || EMAIL.test(str('email').trim()) ? null : 'Enter an email address such as name@example.com',
    personalEmail:
      !str('personalEmail').trim() || EMAIL.test(str('personalEmail').trim()) ? null : 'Enter an email address such as name@example.com',
    // Gender and date of birth are asked for when someone is added, as in Rigo (tax rebate, retirement date).
    ...(initial ? {} : missingOnCreate(d)),
  });
  // Choosing a branch narrows Department to the branch's units and those under no branch.
  const branchUnits = unitsForBranch(units, d.branchId);
  const pickBranch = (v) => {
    setD((p) => ({ ...p, branchId: v, orgUnitId: unitsForBranch(units, v).some((u) => u.value === p.orgUnitId) ? p.orgUnitId : null }));
    fb.clear('branchId');
  };
  // A marital status suggests the tax status (married files as a couple); HR can still choose the other.
  const pickCivil = (v) => {
    setD((p) => ({ ...p, civilStatus: v, ...(v ? { maritalStatus: suggestedTax(v) } : {}) }));
    fb.clear('civilStatus');
  };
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
      <Section title="Introduction">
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
        <Radio.Group
          label="Gender"
          required={!initial}
          description={initial ? undefined : 'The income tax rebate for women depends on it.'}
          value={d.gender ?? ''}
          error={fb.errors.gender}
          onChange={s('gender')}
        >
          <Group gap="lg" mt={6}>
            <Radio value="female" label="Female" />
            <Radio value="male" label="Male" />
            <Radio value="other" label="Other" />
          </Group>
        </Radio.Group>
        {initial ? null : (
          <Stack gap={4}>
            <Text size="sm" fw={500}>
              Profile photo
            </Text>
            <FileUpload purpose="avatar" accept={PHOTO_TYPES} label="Choose a photo" value={d.photo ?? null} onChange={s('photo')} />
            <Text size="xs" c="dimmed">
              PNG, JPG or WebP, up to 4 MB. It can be changed later under Profile.
            </Text>
          </Stack>
        )}
      </Section>
      <Divider />
      <Section
        title="Additional information"
        hint={initial ? 'Parents and other family members are kept under Family on the Profile tab.' : undefined}
      >
        <DateField
          label="Date of birth"
          required={!initial}
          description={initial ? undefined : 'The retirement date and the age rules depend on it.'}
          value={d.dob ?? null}
          error={fb.errors.dob}
          onChange={s('dob')}
        />
        {initial ? null : (
          <>
            <TextInput
              label="Father's name"
              value={str('fatherName')}
              error={fb.errors.fatherName}
              onChange={(e) => s('fatherName')(e.currentTarget.value)}
              maxLength={120}
            />
            <TextInput
              label="Mother's name"
              value={str('motherName')}
              error={fb.errors.motherName}
              onChange={(e) => s('motherName')(e.currentTarget.value)}
              maxLength={120}
            />
          </>
        )}
        <Select
          label="Marital status"
          value={d.civilStatus ?? null}
          error={fb.errors.civilStatus}
          onChange={pickCivil}
          data={CIVIL_STATUS}
          clearable
        />
        <Select
          label="Tax status"
          description="Sets the income tax slab. Married people usually file as a couple."
          value={d.maritalStatus ?? null}
          error={fb.errors.maritalStatus}
          onChange={s('maritalStatus')}
          data={TAX_STATUS}
          clearable
        />
      </Section>
      <Divider />
      <Section title="Appointment" hint="Pay is worked out from the salary assignment under Payroll, which has its own start date.">
        <Select
          label="Hiring method"
          value={d.hiringMethod ?? null}
          error={fb.errors.hiringMethod}
          onChange={s('hiringMethod')}
          data={HIRING_METHODS}
          clearable
        />
        <TextInput
          label="Reference"
          description="Who referred them, or the vacancy notice."
          value={str('hiringReference')}
          error={fb.errors.hiringReference}
          onChange={(e) => s('hiringReference')(e.currentTarget.value)}
          maxLength={120}
        />
        <DateField
          label="Appointment date"
          description="The join date."
          value={d.joinDate ?? null}
          error={fb.errors.joinDate}
          onChange={s('joinDate')}
        />
        <DateField
          label="Probation ends"
          description={PROBATION_HINT}
          value={d.probationEnd ?? null}
          error={fb.errors.probationEnd}
          onChange={s('probationEnd')}
        />
        <TextInput
          label="Appointment letter number"
          value={str('appointmentLetterNo')}
          error={fb.errors.appointmentLetterNo}
          onChange={(e) => s('appointmentLetterNo')(e.currentTarget.value)}
          maxLength={60}
        />
        <DateField
          label="Appointment letter date"
          value={d.appointmentLetterDate ?? null}
          error={fb.errors.appointmentLetterDate}
          onChange={s('appointmentLetterDate')}
        />
      </Section>
      <Divider />
      <Section title="Job placement">
        <ListSelect
          list="levels"
          label="Level"
          value={d.jobLevel ?? null}
          only={titleLevels}
          description={
            levelOutsideTitle(titleLevels, d.jobLevel) ? (
              // A warning, not a refusal: Rigo's own records have such people and they are kept as they are.
              <Text span size="xs" c="orange">
                Not one of the levels of {titleName}: {titleLevels.join(', ')}.
              </Text>
            ) : titleLevels ? (
              `The levels of ${titleName}.`
            ) : undefined
          }
          error={fb.errors.jobLevel}
          onChange={s('jobLevel')}
        />
        <DateField label="Level since" value={d.jobLevelSince ?? null} error={fb.errors.jobLevelSince} onChange={s('jobLevelSince')} />
        {initial ? null : (
          <Select
            label="Job status"
            description="Permanent, contract, trainee and so on (Settings › Worker categories)."
            value={d.workerCategoryId ?? null}
            error={fb.errors.workerCategoryId}
            onChange={s('workerCategoryId')}
            data={categories}
            clearable
            searchable
            nothingFoundMessage="No job status by that name"
          />
        )}
        <DateField
          label="Contract ends"
          description="For a contract or temporary job."
          value={d.contractEnd ?? null}
          error={fb.errors.contractEnd}
          onChange={s('contractEnd')}
        />
        <ListSelect
          list="business-units"
          label="Unit"
          value={d.businessUnit ?? null}
          error={fb.errors.businessUnit}
          onChange={s('businessUnit')}
        />
        <ListSelect
          list="locations"
          label="Location"
          description="Where they work day to day."
          value={d.workLocation ?? null}
          error={fb.errors.workLocation}
          onChange={s('workLocation')}
        />
        {initial ? null : (
          <>
            <Select label="Branch" value={d.branchId ?? null} error={fb.errors.branchId} onChange={pickBranch} data={branches} clearable />
            <Select
              label="Department"
              description={d.branchId ? "The branch's departments and those under no branch." : undefined}
              value={d.orgUnitId ?? null}
              error={fb.errors.orgUnitId}
              onChange={s('orgUnitId')}
              data={branchUnits}
              clearable
              searchable
              nothingFoundMessage="No department or team by that name"
            />
            <TextInput
              label="Designation"
              value={str('designation')}
              error={fb.errors.designation}
              onChange={(e) => s('designation')(e.currentTarget.value)}
            />
            <TextInput label="Grade" value={str('grade')} error={fb.errors.grade} onChange={(e) => s('grade')(e.currentTarget.value)} />
            <Select
              label="Employment type"
              value={d.employmentType ?? 'regular'}
              onChange={s('employmentType')}
              allowDeselect={false}
              data={EMPLOYMENT_TYPES}
            />
            <EmployeePicker
              label="Reports to"
              value={d.managerId ?? null}
              error={fb.errors.managerId}
              onChange={(v) => s('managerId')(v)}
            />
          </>
        )}
        <TextInput
          label="Functional title"
          description="The role as people know it, when it differs from the designation."
          value={str('functionalTitle')}
          error={fb.errors.functionalTitle}
          onChange={(e) => s('functionalTitle')(e.currentTarget.value)}
          maxLength={120}
        />
        <TextInput
          label="Cluster"
          value={str('cluster')}
          error={fb.errors.cluster}
          onChange={(e) => s('cluster')(e.currentTarget.value)}
          maxLength={80}
        />
      </Section>
      {initial ? (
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
              <Field label="Job status">{initial.worker_category_name ?? '—'}</Field>
              <Field label="Branch">{initial.branch_name ?? '—'}</Field>
              <Field label="Department">{initial.org_unit_name ?? '—'}</Field>
              <Field label="Reports to">{initial.manager_name ?? '—'}</Field>
              <Field label="Exit date">{initial.exit_date ? fmtAd(initial.exit_date) : '—'}</Field>
            </SimpleGrid>
            <Group gap="xs">
              {onRecordJobChange ? (
                <Button size="xs" variant="default" leftSection={<IconTimelineEvent size={14} stroke={1.6} />} onClick={onRecordJobChange}>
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
      ) : null}
      <Divider />
      <Section title="Contacts">
        <PhoneField label="Mobile" value={str('phone')} error={fb.errors.phone} onChange={s('phone')} />
        <TextInput
          label="Personal email"
          type="email"
          value={str('personalEmail')}
          error={fb.errors.personalEmail}
          onChange={(e) => s('personalEmail')(e.currentTarget.value)}
        />
        <PhoneField label="Office phone" value={str('workPhone')} error={fb.errors.workPhone} onChange={s('workPhone')} />
        <TextInput
          label="Extension"
          value={str('workExtension')}
          error={fb.errors.workExtension}
          onChange={(e) => s('workExtension')(e.currentTarget.value)}
          maxLength={10}
          inputMode="numeric"
        />
        <PhoneField label="Office mobile" value={str('workMobile')} error={fb.errors.workMobile} onChange={s('workMobile')} />
        <TextInput
          label="Office email"
          type="email"
          value={str('email')}
          error={fb.errors.email}
          onChange={(e) => s('email')(e.currentTarget.value)}
        />
      </Section>
      <Divider />
      <Section title="Schedule">
        <Select label="Shift" value={d.shiftId ?? null} error={fb.errors.shiftId} onChange={s('shiftId')} data={shifts} clearable />
        <MultiSelect
          label="Weekly off days"
          description="A change applies from today. For another date, use Holidays, Weekly off."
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
          label="CIT code"
          value={str('citCode')}
          error={fb.errors.citCode}
          onChange={(e) => s('citCode')(e.currentTarget.value)}
          maxLength={40}
        />
        <TextInput
          label="CIT amount"
          description="A fixed monthly amount, in rupees."
          value={str('citAmount')}
          error={fb.errors.citAmount}
          onChange={(e) => s('citAmount')(e.currentTarget.value)}
          inputMode="decimal"
        />
        <TextInput
          label="CIT rate"
          description="Or a percentage of pay."
          value={str('citRate')}
          error={fb.errors.citRate}
          onChange={(e) => s('citRate')(e.currentTarget.value)}
          inputMode="decimal"
          rightSection={<Text size="sm">%</Text>}
        />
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
          label="Payment mode"
          value={d.payMode ?? null}
          error={fb.errors.payMode}
          onChange={s('payMode')}
          data={PAY_MODES}
          clearable
        />
        <Select
          label="Bank"
          value={d.bankCode ?? null}
          error={fb.errors.bankCode}
          onChange={s('bankCode')}
          data={[
            // A bank as an import wrote it (Rigo's own name, e.g. "Himalayan Bank Limited") stays shown and selectable.
            ...(d.bankCode && !BANKS.includes(d.bankCode) ? [d.bankCode] : []),
            ...BANKS,
          ].map((b) => ({
            value: b,
            label: b === 'OTHER' ? 'Other' : BANKS.includes(b) ? b.replace('_', ' ') : b,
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
