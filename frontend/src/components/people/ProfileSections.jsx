import {
  ActionIcon,
  Alert,
  Autocomplete,
  Badge,
  Button,
  Checkbox,
  Divider,
  Group,
  NumberInput,
  Paper,
  Select,
  SimpleGrid,
  Skeleton,
  Stack,
  TagsInput,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { Drawer } from '@/components/Panel';
import { IconEye, IconLock, IconPencil, IconPlus, IconSend, IconTrash } from '@tabler/icons-react';
import { Fragment, useState } from 'react';
import { people, SECTION_LABEL } from '../../api/people';
import {
  BACKGROUND_SECTIONS,
  COUNTRIES,
  educationGrade,
  FACULTIES,
  GRADE_TYPES,
  LANGUAGES,
  languageText,
  MONTHS,
  passedText,
  SKILL_LEVELS,
  skillText,
  SPEAKING,
  WRITING,
} from '../../lib/backgroundRecords';
import { fmtAd, todayNpt } from '../../lib/format';
import {
  ADDRESS_TYPES,
  addressText,
  ageOn,
  CIVIL_STATUS,
  cleanAddress,
  CORRESPONDENCE,
  districtOptions,
  EMERGENCY_RELATIONS,
  ETHNICITIES,
  HEALTH_STATUS,
  loadDivisions,
  localBodyOptions,
  matchOption,
  OCCUPATIONS,
  provinceOf,
  suggestedTax,
  TAX_STATUS,
  wardsOf,
  withCurrent,
} from '../../lib/personalInfo';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { DateField } from '../BsDatePicker';
import { EmptyState } from '../EmptyState';
import { FileUpload } from '../FileUpload';
import { Field } from '../Kpi';
import { BackgroundForm, BackgroundView, fileIdOf, RecordFileField, RecordFileLink } from './BackgroundRecords';
import { IdsForm, IdsView } from './IdDocuments';

const ICON = { size: 16, stroke: 1.6 };

// A family member's nationality (RigoHR's Family form), Nepali first.
const NATIONALITIES = ['Nepali', 'Indian', 'Bhutanese', 'Bangladeshi', 'Chinese', 'Pakistani', 'Sri Lankan', 'Other'];
const nationalityData = (v) => (v && !NATIONALITIES.includes(v) ? [...NATIONALITIES, v] : NATIONALITIES);

// Health and ethnicity come only to HR (the server leaves them out for anyone else).
const ORDER = [
  'personal',
  'contact',
  'emergency',
  'family',
  'ids',
  'bank',
  'education',
  'experience',
  'skills',
  ...BACKGROUND_SECTIONS,
  'health',
  'ethnicity',
];
const TAX_MODES = [
  { value: 'slab', label: 'Tax slabs' },
  { value: 'flat', label: 'Fixed flat tax rate' },
  { value: 'none', label: 'Do not calculate tax' },
];
const taxModeLabel = (m) => TAX_MODES.find((x) => x.value === m)?.label ?? 'Tax slabs';
const PF_METHODS = [
  { value: 'default', label: 'Default PF' },
  { value: 'fixed', label: 'Fixed amount' },
  { value: 'percent', label: 'Fixed percentage' },
];
const onOff = (on) => (on ? 'On' : 'Off');
const num = (v) => Number(v ?? 0);
const pctText = (r) => (r == null || r === '' ? '' : `${Number((Number(r) * 100).toFixed(2))}%`);
const SECRET = new Set(['pan', 'bankAccount', 'citizenshipNo', 'passportNo', 'licenceNo', 'nationalId']);

const GENDER = [
  { value: 'male', label: 'Male' },
  { value: 'female', label: 'Female' },
  { value: 'other', label: 'Other' },
];
const BLOOD = ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'];
const PROVINCES = ['Koshi', 'Madhesh', 'Bagmati', 'Gandaki', 'Lumbini', 'Karnali', 'Sudurpashchim'];
const RELATIONS = [
  ['spouse', 'Spouse'],
  ['father', 'Father'],
  ['mother', 'Mother'],
  ['son', 'Son'],
  ['daughter', 'Daughter'],
  ['sibling', 'Sibling'],
  ['brother', 'Brother'],
  ['sister', 'Sister'],
  ['father_in_law', 'Father-in-law'],
  ['mother_in_law', 'Mother-in-law'],
  ['grandfather', 'Grandfather'],
  ['grandmother', 'Grandmother'],
  ['other', 'Other'],
].map(([value, label]) => ({ value: value, label: label }));
const LEVELS = [
  ['see', 'SEE / SLC'],
  ['plus_two', '+2 / Intermediate'],
  ['diploma', 'Diploma'],
  ['bachelor', "Bachelor's"],
  ['master', "Master's"],
  ['mphil', 'MPhil'],
  ['phd', 'PhD'],
  ['school', 'School level'],
  ['vocational', 'Vocational'],
  ['professional', 'Professional'],
  ['literate', 'Literate'],
  ['illiterate', 'Illiterate'],
  ['other', 'Other'],
].map(([value, label]) => ({ value: value, label: label }));
const label = (opts, v) => (v ? (opts.find((o) => o.value === v)?.label ?? v) : '—');
const yesNo = (v) => (v ? 'Yes' : 'No');
const isMasked = (v) => typeof v === 'string' && v.startsWith('••••');

/** Read-only view of one section. */
/** Rigo's Retirement Fund block (PS-17): each fund with an On or Off word, then what each one is. */
function RetirementView({ r, status }) {
  const regime = status?.regime;
  const ownPf = r.pfMethod !== 'default';
  const pfText = ownPf
    ? r.pfMethod === 'fixed'
      ? `Fixed amount ${num(r.pfValue).toLocaleString('en-IN')}`
      : `${num(r.pfValue)}% of ${(r.pfBaseCodes ?? ['BASIC']).join(' + ')}`
    : 'Default PF';
  return (
    <SimpleGrid cols={{ base: 1, xs: 2, md: 3 }} spacing="md">
      <Field label="SSF">{onOff(regime === 'ssf' && !r.ssfPayToEmployee)}</Field>
      <Field label="Pay SSF to employee">{onOff(r.ssfPayToEmployee)}</Field>
      <Field label="PF">{regime === 'pf' || ownPf ? `On, ${pfText}` : 'Off'}</Field>
      <Field label="Other fund">
        {num(status?.otherFundAnnual) > 0 ? `On, ${num(status.otherFundAnnual).toLocaleString('en-IN')} a year` : 'Off'}
      </Field>
      <Field label="CIT">{num(status?.citMonthly) > 0 ? `On, ${num(status.citMonthly).toLocaleString('en-IN')} a month` : 'Off'}</Field>
      <Field label="External CIT">
        {num(status?.externalCit) > 0 ? `On, ${num(status.externalCit).toLocaleString('en-IN')} a year` : 'Off'}
      </Field>
    </SimpleGrid>
  );
}

function SectionView({ section, p, status, employeeId }) {
  switch (section) {
    case 'personal':
      return (
        <SimpleGrid cols={{ base: 1, xs: 2, md: 3 }} spacing="md">
          <Field label="Gender">{label(GENDER, p.personal.gender)}</Field>
          <Field label="Date of birth">
            {p.personal.dob ? `${fmtAd(p.personal.dob)} · ${ageOn(p.personal.dob, todayNpt()) ?? '—'} years` : '—'}
          </Field>
          <Field label="Marital status">{label(CIVIL_STATUS, p.personal.civilStatus)}</Field>
          <Field label="Tax status">{label(TAX_STATUS, p.personal.maritalStatus)}</Field>
          <Field label="Blood group">{p.personal.bloodGroup ?? '—'}</Field>
          <Field label="Nationality">{p.personal.nationality ?? '—'}</Field>
        </SimpleGrid>
      );
    case 'contact':
      return (
        <SimpleGrid cols={{ base: 1, xs: 2, md: 3 }} spacing="md">
          <Field label="Personal email">{p.contact.personalEmail ?? '—'}</Field>
          <Field label="Personal phone">{p.contact.personalPhone ?? '—'}</Field>
          <Field label="Work phone">{p.contact.workPhone ?? '—'}</Field>
          <Field label="Permanent address">{addressText(p.contact.permanentAddress)}</Field>
          <Field label="Current address">{p.contact.sameAddress ? 'Same as permanent' : addressText(p.contact.temporaryAddress)}</Field>
          <Field label="Current address type">{label(ADDRESS_TYPES, p.contact.addressType)}</Field>
          <Field label="Correspondence to">{label(CORRESPONDENCE, p.contact.correspondence)}</Field>
          <Field label="Geo location">{p.contact.geoLocation ?? '—'}</Field>
        </SimpleGrid>
      );
    case 'retirement':
      return <RetirementView r={p.retirement} status={status} />;
    case 'tax':
      return (
        <SimpleGrid cols={{ base: 1, xs: 2, md: 3 }} spacing="md">
          <Field label="Income tax">{taxModeLabel(p.tax.taxMode)}</Field>
          {p.tax.taxMode === 'flat' ? <Field label="Flat tax rate">{pctText(p.tax.flatTaxRate)}</Field> : null}
        </SimpleGrid>
      );
    case 'bank':
      return (
        <SimpleGrid cols={{ base: 1, xs: 2, md: 3 }} spacing="md">
          <Field label="Bank">{p.bank.bankCode ?? '—'}</Field>
          <Field label="Branch">{p.bank.bankBranch ?? '—'}</Field>
          <Field label="Account number">{p.bank.bankAccount ?? '—'}</Field>
        </SimpleGrid>
      );
    case 'ids':
      return <IdsView ids={p.ids} />;
    case 'emergency':
      return p.emergency.contacts.length ? (
        <Stack gap="xs">
          {p.emergency.contacts.map((c, i) => (
            <Group key={i} justify="space-between" wrap="wrap" gap="xs">
              <Text size="sm" fw={500}>
                {c.name}{' '}
                <Text span c="dimmed" size="sm">
                  ({c.relation})
                </Text>
              </Text>
              <Text size="sm" className="num">
                {[c.phone, c.altPhone].filter(Boolean).join(', ')}
              </Text>
            </Group>
          ))}
        </Stack>
      ) : (
        <Text size="sm" c="dimmed">
          No emergency contact yet. Add at least one.
        </Text>
      );
    case 'family':
      return p.family.members.length ? (
        <Stack gap="xs">
          {p.family.members.map((m, i) => (
            <Group key={i} justify="space-between" wrap="wrap" gap="xs">
              <Text size="sm" fw={500}>
                {m.name}{' '}
                <Text span c="dimmed" size="sm">
                  ({label(RELATIONS, m.relation)}
                  {m.dob ? `, born ${fmtAd(m.dob)}, ${ageOn(m.dob, todayNpt())} years` : ''})
                </Text>
              </Text>
              <Group gap={6}>
                {m.insuranceEligible ? (
                  <Badge size="sm" variant="light" color="gray">
                    Health insurance
                  </Badge>
                ) : null}
                {m.isDependent ? (
                  <Badge size="sm" variant="light" color="gray">
                    Dependent
                  </Badge>
                ) : null}
                {m.isNominee ? (
                  <Badge size="sm" variant="light" color="gray">
                    Nominee {m.nomineeShare}%
                  </Badge>
                ) : null}
              </Group>
              {[
                m.occupation,
                m.nationality,
                m.citizenshipNo ? `Citizenship ${m.citizenshipNo}` : null,
                m.nationalId ? `National ID ${m.nationalId}` : null,
                m.isNominee && m.nomineeAddress ? addressText(m.nomineeAddress) : null,
                m.note,
              ].some(Boolean) ? (
                <Text size="xs" c="dimmed" w="100%">
                  {[
                    m.occupation,
                    m.nationality,
                    m.citizenshipNo ? `Citizenship ${m.citizenshipNo}` : null,
                    m.nationalId ? `National ID ${m.nationalId}` : null,
                    m.isNominee && m.nomineeAddress ? addressText(m.nomineeAddress) : null,
                    m.note,
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </Text>
              ) : null}
            </Group>
          ))}
        </Stack>
      ) : (
        <Text size="sm" c="dimmed">
          No family members recorded. Nominees for SSF and gratuity are chosen here.
        </Text>
      );
    case 'education':
      return p.education.items.length ? (
        <Stack gap="xs">
          {p.education.items.map((e, i) => (
            <div key={i}>
              <Text size="sm" fw={500}>
                {[label(LEVELS, e.level), e.degree, e.faculty, e.field].filter((x) => x && x !== '—').join(', ')}
              </Text>
              <Text size="xs" c="dimmed">
                {[e.institution, e.board, e.country, passedText(e) ?? [e.startYear, e.endYear].filter(Boolean).join('–'), educationGrade(e)]
                  .filter(Boolean)
                  .join(' · ')}
              </Text>
              {e.majorSubjects ? (
                <Text size="xs" c="dimmed">
                  Major subjects: {e.majorSubjects}
                </Text>
              ) : null}
              <RecordFileLink employeeId={employeeId} fileId={e.fileId} />
            </div>
          ))}
        </Stack>
      ) : (
        <Text size="sm" c="dimmed">
          No education recorded.
        </Text>
      );
    case 'experience':
      return p.experience.items.length ? (
        <Stack gap="xs">
          {p.experience.items.map((e, i) => (
            <div key={i}>
              <Text size="sm" fw={500}>
                {[e.designation, e.organisation].filter(Boolean).join(' at ')}
              </Text>
              <Text size="xs" c="dimmed">
                {[e.place, e.country].filter(Boolean).join(', ')}
                {e.place || e.country ? ' · ' : ''}
                {[e.fromDate ? fmtAd(e.fromDate) : null, e.toDate ? fmtAd(e.toDate) : null].filter(Boolean).join(' to ')}
                {e.reasonForLeaving ? ` · Left: ${e.reasonForLeaving}` : ''}
              </Text>
            </div>
          ))}
        </Stack>
      ) : (
        <Text size="sm" c="dimmed">
          No previous employment recorded.
        </Text>
      );
    case 'skills':
      return p.skills.skills.length || p.skills.languages.length ? (
        <Stack gap="xs">
          {p.skills.skills.length ? (
            <Group gap={6}>
              {p.skills.skills.map((s, i) => (
                <Badge key={`s${i}`} variant="light" color="gray">
                  {skillText(s)}
                </Badge>
              ))}
            </Group>
          ) : null}
          {p.skills.skills
            .filter((s) => s.fileId)
            .map((s, i) => (
              <Text key={`f${i}`} size="xs" c="dimmed">
                {s.name}: <RecordFileLink employeeId={employeeId} fileId={s.fileId} />
              </Text>
            ))}
          {p.skills.languages.map((l, i) => (
            <Text key={`l${i}`} size="sm">
              {languageText(l)}
            </Text>
          ))}
        </Stack>
      ) : (
        <Text size="sm" c="dimmed">
          No skills or languages listed.
        </Text>
      );
    case 'health':
      return (
        <SimpleGrid cols={{ base: 1, xs: 2, md: 3 }} spacing="md">
          <Field label="Height (feet-inch)">{p.health.height ?? '—'}</Field>
          <Field label="Weight">{p.health.weightKg != null ? `${p.health.weightKg} kg` : '—'}</Field>
          <Field label="Birthmark">{p.health.birthmark ?? '—'}</Field>
          <Field label="Health status">{label(HEALTH_STATUS, p.health.healthStatus)}</Field>
          <Field label="Health condition">{p.health.healthCondition ?? '—'}</Field>
          <Field label="Ongoing treatment">{p.health.ongoingTreatment ?? '—'}</Field>
          <Field label="Disability">
            {[yesNo(p.health.disability), p.health.disability ? p.health.disabilityNote : null].filter(Boolean).join(', ')}
          </Field>
        </SimpleGrid>
      );
    case 'ethnicity':
      return <Field label="Ethnicity">{p.ethnicity.ethnicity ?? '—'}</Field>;
    default:
      return BACKGROUND_SECTIONS.includes(section) ? (
        <BackgroundView section={section} items={p[section].items} employeeId={employeeId} />
      ) : null;
  }
}

/** The value an edit form starts from: secret numbers start empty (blank keeps the stored one). */
export function initialValue(section, p) {
  const v = structuredClone(p[section]);
  for (const k of Object.keys(v)) if (SECRET.has(k)) v[k] = '';
  return v;
}

/** Strip what the server should not receive: empty secrets (unchanged), empty strings become null in flat sections. */
export function toPayload(section, v) {
  const out = {};
  const listSections = ['emergency', 'family', 'education', 'experience', 'skills', ...BACKGROUND_SECTIONS];
  if (listSections.includes(section)) {
    // A record's file is its saved id or a new upload (sent as its id).
    const clean = (o) =>
      Object.fromEntries(
        Object.entries(o).map(([k, x]) => [
          k,
          k === 'fileId' ? fileIdOf(x) : x === '' ? null : x && typeof x === 'object' && !Array.isArray(x) ? cleanAddress(x) : x,
        ]),
      );
    for (const [k, x] of Object.entries(v)) out[k] = Array.isArray(x) ? x.map((i) => (i && typeof i === 'object' ? clean(i) : i)) : x;
    return out;
  }
  for (const [k, x] of Object.entries(v)) {
    if (SECRET.has(k)) {
      if (typeof x === 'string' && x.trim()) out[k] = x.trim();
      continue;
    }
    if (x && typeof x === 'object' && !Array.isArray(x)) {
      const a = Object.fromEntries(Object.entries(x).filter(([, y]) => y !== '' && y !== null && y !== undefined));
      out[k] = Object.keys(a).length ? a : null;
      continue;
    }
    out[k] = x === '' ? null : x;
  }
  return out;
}

/**
 * A Nepal address: province, district and local body chosen from Nepal's list (each narrowing the next), ward and two
 * locality lines. A value the list does not have (as an import brought it) stays selectable and is kept.
 */
function AddressFields({ value, onChange, title, divs }) {
  const a = value ?? {};
  const set = (patch) => onChange({ ...a, ...patch });
  const districts = withCurrent(districtOptions(divs, a.province), a.district);
  const bodies = withCurrent(localBodyOptions(divs, a.district), a.municipality);
  const wards = wardsOf(divs, a.district, a.municipality);
  return (
    <Stack gap="xs">
      {title ? (
        <Text size="sm" fw={600}>
          {title}
        </Text>
      ) : null}
      <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs">
        <TextInput label="Country" placeholder="Nepal" value={a.country ?? ''} onChange={(e) => set({ country: e.currentTarget.value })} />
        <Select
          label="Province"
          clearable
          data={withCurrent(PROVINCES, a.province)}
          value={matchOption(PROVINCES, a.province)}
          onChange={(x) =>
            set({ province: x, ...(x && a.district && provinceOf(divs, a.district) !== x ? { district: null, municipality: null } : {}) })
          }
        />
        <Select
          label="District"
          searchable
          clearable
          data={districts}
          value={matchOption(districts, a.district)}
          onChange={(x) =>
            set({ district: x, province: a.province || provinceOf(divs, x) || null, ...(x !== a.district ? { municipality: null } : {}) })
          }
          nothingFoundMessage="No district by that name"
        />
        <Select
          label="Local body"
          searchable
          clearable
          data={bodies}
          value={matchOption(bodies, a.municipality)}
          onChange={(x) => set({ municipality: x })}
          nothingFoundMessage={a.district ? 'Not a local body of this district' : 'Choose the district first'}
        />
        <NumberInput
          label="Ward no."
          min={1}
          max={wards ?? 40}
          value={a.ward ?? ''}
          onChange={(x) => set({ ward: x === '' ? null : Number(x) })}
          description={wards ? `1 to ${wards}` : undefined}
        />
      </SimpleGrid>
      <TextInput label="House no. and locality" value={a.street ?? ''} onChange={(e) => set({ street: e.currentTarget.value })} />
      <TextInput label="Locality, second line" value={a.street2 ?? ''} onChange={(e) => set({ street2: e.currentTarget.value })} />
    </Stack>
  );
}

/** A repeated list editor: one card per entry, add and remove. */
function ListEditor({ items, onChange, blank, render, addLabel, max }) {
  return (
    <Stack gap="sm">
      {items.map((it, i) => (
        <Paper key={i} withBorder p="sm">
          <Group justify="flex-end" mb={-8}>
            <ActionIcon
              variant="subtle"
              color="red"
              size="sm"
              onClick={() => onChange(items.filter((_, j) => j !== i))}
              aria-label="Remove"
            >
              <IconTrash size={14} stroke={1.6} />
            </ActionIcon>
          </Group>
          <Stack gap="xs">{render(it, (k, v) => onChange(items.map((x, j) => (j === i ? { ...x, [k]: v } : x))))}</Stack>
        </Paper>
      ))}
      {items.length < max ? (
        <Button variant="default" size="xs" leftSection={<IconPlus {...ICON} />} onClick={() => onChange([...items, { ...blank }])}>
          {addLabel}
        </Button>
      ) : null}
    </Stack>
  );
}

const EVERY_FIELD = () => true;

/** Fields side by side, as many columns as are shown (a picked form can show one of a pair). */
function FieldRow({ cols, children }) {
  const shown = children.filter(Boolean);
  if (!shown.length) return null;
  return (
    <SimpleGrid cols={{ base: 1, xs: Math.min(cols, shown.length) }} spacing="xs">
      {shown.map((node, i) => (
        <Fragment key={i}>{node}</Fragment>
      ))}
    </SimpleGrid>
  );
}

/**
 * One section's form. `pick(key)` keeps only some fields of the personal, contact, bank and ID sections (self-onboarding
 * shows the required ones first and the rest under "Other details"); by default every field.
 */
export function SectionForm({ section, value, onChange, masked, employeeId, pick = EVERY_FIELD }) {
  const needsPlaces = section === 'contact' || section === 'family' || section === 'ids';
  const places = useQuery(() => (needsPlaces ? loadDivisions(people.nepalDivisions) : Promise.resolve(null)), [needsPlaces]);
  const divs = places.data;
  const set = (k, x) => onChange({ ...value, [k]: x });
  const s = (k) => value[k] ?? '';
  const keep = (k, current) => (current ? `Leave blank to keep ${current}` : undefined);
  const f = (k, node) => (pick(k) ? node : null);
  switch (section) {
    case 'retirement':
      return (
        <Stack gap="sm">
          <Checkbox
            label="Pay SSF to employee"
            description="The employer's SSF share is paid with the salary as taxable pay; nothing is deducted or deposited."
            checked={!!value.ssfPayToEmployee}
            onChange={(e) => set('ssfPayToEmployee', e.currentTarget.checked)}
          />
          <Select
            label="PF deduction"
            data={PF_METHODS}
            allowDeselect={false}
            value={s('pfMethod') || 'default'}
            onChange={(x) => onChange({ ...value, pfMethod: x || 'default', pfValue: x === 'default' ? null : value.pfValue })}
          />
          {value.pfMethod === 'fixed' || value.pfMethod === 'percent' ? (
            <NumberInput
              label={value.pfMethod === 'fixed' ? 'Amount a month' : 'Percentage'}
              description="Deducted as provident fund, beside the SSF if the employee contributes to it."
              min={0.01}
              max={value.pfMethod === 'percent' ? 100 : undefined}
              decimalScale={2}
              value={value.pfValue == null || value.pfValue === '' ? '' : Number(value.pfValue)}
              onChange={(x) => set('pfValue', x === '' ? null : String(x))}
              required
            />
          ) : null}
          {value.pfMethod === 'percent' ? (
            <TagsInput
              label="Of these heads"
              description="Head codes, for example BASIC and DA."
              value={value.pfBaseCodes ?? ['BASIC']}
              onChange={(x) => set('pfBaseCodes', x.map((c) => c.trim().toUpperCase()).filter(Boolean))}
            />
          ) : null}
          <Text size="sm" c="dimmed" className="hj-note">
            CIT, other funds and external CIT are on the employee's tax declaration. The change needs a second HR approval when that
            safeguard is on.
          </Text>
        </Stack>
      );
    case 'tax':
      return (
        <Stack gap="sm">
          <Select
            label="Income tax"
            data={TAX_MODES}
            allowDeselect={false}
            value={s('taxMode') || 'slab'}
            onChange={(x) => onChange({ ...value, taxMode: x || 'slab', flatTaxRate: x === 'flat' ? value.flatTaxRate : null })}
          />
          {value.taxMode === 'flat' ? (
            <NumberInput
              label="Flat tax rate (%)"
              description="Withheld on each month's taxable pay, whatever the year-to-date."
              min={0.01}
              max={100}
              decimalScale={2}
              value={value.flatTaxRate == null || value.flatTaxRate === '' ? '' : Number((Number(value.flatTaxRate) * 100).toFixed(2))}
              onChange={(x) => set('flatTaxRate', x === '' ? null : (Number(x) / 100).toFixed(4))}
              required
            />
          ) : null}
          {value.taxMode && value.taxMode !== 'slab' ? (
            <Text size="sm" c="dimmed" className="hj-note">
              {value.taxMode === 'none'
                ? 'No income tax is withheld for this employee. The payslip says why.'
                : 'Tax is not worked out on the slabs: no projection and no social security tax band.'}{' '}
              The change needs a second HR approval when that safeguard is on.
            </Text>
          ) : null}
        </Stack>
      );
    case 'personal':
      return (
        <Stack gap="sm">
          {f('gender', <Select label="Gender" clearable data={GENDER} value={s('gender') || null} onChange={(x) => set('gender', x)} />)}
          {f(
            'dob',
            <DateField
              label="Date of birth"
              value={s('dob') || null}
              onChange={(x) => set('dob', x)}
              description={s('dob') ? `${ageOn(s('dob'), todayNpt()) ?? '—'} years old` : undefined}
            />,
          )}
          {f(
            'maritalStatus',
            <Select
              label="Marital status"
              clearable
              data={CIVIL_STATUS}
              value={s('civilStatus') || null}
              onChange={(x) =>
                onChange({ ...value, civilStatus: x, ...(x && x !== value.civilStatus ? { maritalStatus: suggestedTax(x) } : {}) })
              }
            />,
          )}
          {f(
            'maritalStatus',
            <Select
              label="Tax status"
              clearable
              data={TAX_STATUS}
              value={s('maritalStatus') || null}
              onChange={(x) => set('maritalStatus', x)}
              description="Sets the income tax slab. It follows the marital status (married people file as a couple); change it only where the tax law allows."
            />,
          )}
          {f(
            'bloodGroup',
            <Select label="Blood group" clearable data={BLOOD} value={s('bloodGroup') || null} onChange={(x) => set('bloodGroup', x)} />,
          )}
          {f(
            'nationality',
            <TextInput label="Nationality" value={s('nationality')} onChange={(e) => set('nationality', e.currentTarget.value)} />,
          )}
        </Stack>
      );
    case 'contact': {
      const reach = [
        f(
          'personalEmail',
          <TextInput
            label="Personal email"
            type="email"
            value={s('personalEmail')}
            onChange={(e) => set('personalEmail', e.currentTarget.value)}
          />,
        ),
        <FieldRow key="phones" cols={2}>
          {[
            f(
              'personalPhone',
              <TextInput
                label="Personal phone"
                value={s('personalPhone')}
                onChange={(e) => set('personalPhone', e.currentTarget.value)}
                placeholder="98XXXXXXXX"
              />,
            ),
            f(
              'workPhone',
              <TextInput label="Work phone" value={s('workPhone')} onChange={(e) => set('workPhone', e.currentTarget.value)} />,
            ),
          ]}
        </FieldRow>,
      ];
      // The current address with its type, the address for letters and the location go with the temporary address.
      const current = (
        <Stack gap="sm">
          <Checkbox
            label="My permanent and current address are the same"
            checked={!!value.sameAddress}
            onChange={(e) => set('sameAddress', e.currentTarget.checked)}
          />
          {!value.sameAddress ? (
            <AddressFields
              title="Current address"
              divs={divs}
              value={value.temporaryAddress}
              onChange={(a) => set('temporaryAddress', a)}
            />
          ) : null}
          <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs">
            <Select
              label="Current address type"
              clearable
              data={ADDRESS_TYPES}
              value={s('addressType') || null}
              onChange={(x) => set('addressType', x)}
            />
            <Select
              label="Preferred address for correspondence"
              clearable
              data={CORRESPONDENCE}
              value={s('correspondence') || null}
              onChange={(x) => set('correspondence', x)}
            />
          </SimpleGrid>
          <TextInput
            label="Geo location"
            placeholder="27.7172,85.3240"
            description="Latitude,longitude. In Google Maps, right-click the place and click the numbers to copy them."
            value={s('geoLocation')}
            onChange={(e) => set('geoLocation', e.currentTarget.value)}
          />
        </Stack>
      );
      const blocks = [
        pick('personalEmail') || pick('personalPhone') || pick('workPhone') ? (
          <Stack gap="sm">
            {reach.map((node, i) => (
              <Fragment key={i}>{node}</Fragment>
            ))}
          </Stack>
        ) : null,
        f(
          'permanentAddress',
          <AddressFields
            title="Permanent address"
            divs={divs}
            value={value.permanentAddress}
            onChange={(a) => set('permanentAddress', a)}
          />,
        ),
        f('temporaryAddress', current),
      ].filter(Boolean);
      return (
        <Stack gap="sm">
          {blocks.map((b, i) => (
            <Fragment key={i}>
              {i ? <Divider /> : null}
              {b}
            </Fragment>
          ))}
        </Stack>
      );
    }
    case 'bank':
      return (
        <Stack gap="sm">
          {f(
            'bankCode',
            <TextInput
              label="Bank"
              placeholder="e.g. NABIL"
              value={s('bankCode')}
              onChange={(e) => set('bankCode', e.currentTarget.value.toUpperCase())}
            />,
          )}
          {f('bankBranch', <TextInput label="Branch" value={s('bankBranch')} onChange={(e) => set('bankBranch', e.currentTarget.value)} />)}
          {f(
            'bankAccount',
            <TextInput
              label="Account number"
              value={s('bankAccount')}
              onChange={(e) => set('bankAccount', e.currentTarget.value.replace(/\s/g, ''))}
              {...(keep('bankAccount', masked.bank.bankAccount) ? { description: keep('bankAccount', masked.bank.bankAccount) } : {})}
              autoComplete="off"
            />,
          )}
        </Stack>
      );
    case 'ids':
      return <IdsForm value={value} onChange={onChange} masked={masked.ids} employeeId={employeeId} divs={divs} pick={pick} />;
    case 'emergency':
      return (
        <ListEditor
          items={value.contacts ?? []}
          onChange={(x) => set('contacts', x)}
          max={5}
          addLabel="Add a contact"
          blank={{ name: '', relation: '', phone: '', altPhone: '', address: '' }}
          render={(c, up) => (
            <>
              <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs">
                <TextInput label="Name" required value={c.name} onChange={(e) => up('name', e.currentTarget.value)} />
                <Select
                  label="Relation"
                  required
                  searchable
                  data={withCurrent(EMERGENCY_RELATIONS, c.relation)}
                  value={c.relation ? matchOption(EMERGENCY_RELATIONS, c.relation) : null}
                  onChange={(x) => up('relation', x ?? '')}
                  allowDeselect={false}
                />
                <TextInput label="Phone" required value={c.phone} onChange={(e) => up('phone', e.currentTarget.value)} />
                <TextInput label="Other phone" value={c.altPhone ?? ''} onChange={(e) => up('altPhone', e.currentTarget.value)} />
              </SimpleGrid>
              <TextInput label="Address" value={c.address ?? ''} onChange={(e) => up('address', e.currentTarget.value)} />
            </>
          )}
        />
      );
    case 'family': {
      const members = value.members ?? [];
      const total = members.filter((m) => m.isNominee).reduce((acc, m) => acc + (Number(m.nomineeShare) || 0), 0);
      return (
        <Stack gap="sm">
          <ListEditor
            items={members}
            onChange={(x) => set('members', x)}
            max={20}
            addLabel="Add a family member"
            blank={{
              name: '',
              relation: 'spouse',
              dob: null,
              occupation: '',
              phone: '',
              isDependent: false,
              isNominee: false,
              nomineeShare: null,
              nationality: null,
              citizenshipNo: '',
              nationalId: '',
              insuranceEligible: false,
              note: '',
              nomineeAddress: null,
            }}
            render={(m, up) => (
              <>
                <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs">
                  <TextInput label="Name" required value={m.name} onChange={(e) => up('name', e.currentTarget.value)} />
                  <Select
                    label="Relation"
                    data={RELATIONS}
                    value={m.relation}
                    onChange={(x) => up('relation', x ?? 'other')}
                    allowDeselect={false}
                  />
                  <DateField label="Date of birth" value={m.dob ?? null} onChange={(x) => up('dob', x)} />
                  <Select
                    label="Occupation"
                    clearable
                    data={withCurrent(OCCUPATIONS, m.occupation)}
                    value={m.occupation ? matchOption(OCCUPATIONS, m.occupation) : null}
                    onChange={(x) => up('occupation', x ?? '')}
                  />
                  <Select
                    label="Nationality"
                    data={nationalityData(m.nationality)}
                    value={m.nationality || null}
                    clearable
                    searchable
                    onChange={(x) => up('nationality', x)}
                  />
                  <TextInput label="Phone" value={m.phone ?? ''} onChange={(e) => up('phone', e.currentTarget.value)} />
                  <TextInput
                    label="Citizenship no."
                    value={m.citizenshipNo ?? ''}
                    onChange={(e) => up('citizenshipNo', e.currentTarget.value)}
                    description={isMasked(m.citizenshipNo) ? 'Kept as it is; type a new number to change it' : undefined}
                    autoComplete="off"
                  />
                  <TextInput
                    label="National ID no."
                    value={m.nationalId ?? ''}
                    onChange={(e) => up('nationalId', e.currentTarget.value)}
                    description={isMasked(m.nationalId) ? 'Kept as it is; type a new number to change it' : undefined}
                    autoComplete="off"
                  />
                </SimpleGrid>
                <TextInput label="Note" value={m.note ?? ''} onChange={(e) => up('note', e.currentTarget.value)} maxLength={240} />
                <Group gap="lg" align="flex-end">
                  <Checkbox label="Dependent" checked={m.isDependent} onChange={(e) => up('isDependent', e.currentTarget.checked)} />
                  <Checkbox
                    label="Eligible for health insurance"
                    checked={!!m.insuranceEligible}
                    onChange={(e) => up('insuranceEligible', e.currentTarget.checked)}
                  />
                  <Checkbox
                    label="Nominee"
                    checked={m.isNominee}
                    onChange={(e) => {
                      const on = e.currentTarget.checked;
                      up('isNominee', on);
                      if (!on) up('nomineeShare', null);
                    }}
                  />
                  {m.isNominee ? (
                    <NumberInput
                      label="Share %"
                      w={110}
                      min={1}
                      max={100}
                      value={m.nomineeShare ?? ''}
                      onChange={(x) => up('nomineeShare', x === '' ? null : Number(x))}
                    />
                  ) : null}
                </Group>
                {m.isNominee ? (
                  <AddressFields title="Nominee address" divs={divs} value={m.nomineeAddress} onChange={(a) => up('nomineeAddress', a)} />
                ) : null}
              </>
            )}
          />
          {members.some((m) => m.isNominee) ? (
            <Text size="xs" c={Math.abs(total - 100) < 0.01 ? 'dimmed' : 'red'}>
              Nominee shares add up to {total}%{Math.abs(total - 100) < 0.01 ? '.' : '; they must total 100%.'}
            </Text>
          ) : null}
        </Stack>
      );
    }
    case 'education':
      return (
        <ListEditor
          items={value.items ?? []}
          onChange={(x) => set('items', x)}
          max={15}
          addLabel="Add a qualification"
          blank={{
            level: 'bachelor',
            degree: '',
            field: '',
            institution: '',
            board: '',
            startYear: null,
            endYear: null,
            result: '',
            faculty: '',
            country: 'Nepal',
            passedMonth: null,
            gradeType: 'percent',
            majorSubjects: '',
            fileId: null,
          }}
          render={(e, up) => (
            <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs">
              <Select label="Level" data={LEVELS} value={e.level} onChange={(x) => up('level', x ?? 'other')} allowDeselect={false} />
              <TextInput
                label="Degree"
                placeholder="e.g. BE Computer"
                value={e.degree ?? ''}
                onChange={(ev) => up('degree', ev.currentTarget.value)}
              />
              <TextInput label="Institution" required value={e.institution} onChange={(ev) => up('institution', ev.currentTarget.value)} />
              <TextInput label="Board or university" value={e.board ?? ''} onChange={(ev) => up('board', ev.currentTarget.value)} />
              <NumberInput
                label="Start year"
                min={1950}
                max={2200}
                value={e.startYear ?? ''}
                onChange={(x) => up('startYear', x === '' ? null : Number(x))}
              />
              <NumberInput
                label="End year"
                min={1950}
                max={2200}
                value={e.endYear ?? ''}
                onChange={(x) => up('endYear', x === '' ? null : Number(x))}
              />
              <TextInput label="Field" value={e.field ?? ''} onChange={(ev) => up('field', ev.currentTarget.value)} />
              <Autocomplete label="Faculty" data={FACULTIES} value={e.faculty ?? ''} onChange={(x) => up('faculty', x)} />
              <Autocomplete label="Country" data={COUNTRIES} value={e.country ?? ''} onChange={(x) => up('country', x)} />
              <Select
                label="Passed month"
                clearable
                data={MONTHS}
                value={e.passedMonth ? String(e.passedMonth) : null}
                onChange={(x) => up('passedMonth', x ? Number(x) : null)}
              />
              <Group gap="xs" align="flex-end" wrap="nowrap">
                <Select
                  label="Grade"
                  data={GRADE_TYPES}
                  value={e.gradeType ?? null}
                  onChange={(x) => up('gradeType', x)}
                  w={90}
                  allowDeselect={false}
                />
                <TextInput
                  label={e.gradeType === 'gpa' ? 'GPA' : e.gradeType === 'percent' ? 'Percentage' : 'Result'}
                  value={e.result ?? ''}
                  onChange={(ev) => up('result', ev.currentTarget.value)}
                  style={{ flex: 1 }}
                />
              </Group>
              <Textarea
                label="Major subjects"
                autosize
                minRows={1}
                value={e.majorSubjects ?? ''}
                onChange={(ev) => up('majorSubjects', ev.currentTarget.value)}
              />
              <RecordFileField employeeId={employeeId} value={e.fileId ?? null} onChange={(f) => up('fileId', f)} />
            </SimpleGrid>
          )}
        />
      );
    case 'experience':
      return (
        <ListEditor
          items={value.items ?? []}
          onChange={(x) => set('items', x)}
          max={20}
          addLabel="Add a previous job"
          blank={{
            organisation: '',
            designation: '',
            place: '',
            country: 'Nepal',
            fromDate: null,
            toDate: null,
            responsibilities: '',
            reasonForLeaving: '',
          }}
          render={(e, up) => (
            <>
              <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs">
                <TextInput
                  label="Organisation"
                  required
                  value={e.organisation}
                  onChange={(ev) => up('organisation', ev.currentTarget.value)}
                />
                <TextInput label="Designation" value={e.designation ?? ''} onChange={(ev) => up('designation', ev.currentTarget.value)} />
                <TextInput label="Place" value={e.place ?? ''} onChange={(ev) => up('place', ev.currentTarget.value)} />
                <Autocomplete label="Country" data={COUNTRIES} value={e.country ?? ''} onChange={(x) => up('country', x)} />
                <DateField label="From" value={e.fromDate ?? null} onChange={(x) => up('fromDate', x)} />
                <DateField label="To" value={e.toDate ?? null} onChange={(x) => up('toDate', x)} />
              </SimpleGrid>
              <Textarea
                label="Responsibilities"
                autosize
                minRows={2}
                value={e.responsibilities ?? ''}
                onChange={(ev) => up('responsibilities', ev.currentTarget.value)}
              />
              <TextInput
                label="Reason for leaving"
                value={e.reasonForLeaving ?? ''}
                onChange={(ev) => up('reasonForLeaving', ev.currentTarget.value)}
              />
            </>
          )}
        />
      );
    case 'health':
      return (
        <Stack gap="sm">
          <Text size="sm" c="dimmed">
            Visible to HR only.
          </Text>
          <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs">
            <TextInput
              label="Height (feet-inch)"
              placeholder="5-10"
              value={s('height')}
              onChange={(e) => set('height', e.currentTarget.value)}
            />
            <NumberInput
              label="Weight (kg)"
              min={1}
              max={399}
              decimalScale={1}
              value={value.weightKg ?? ''}
              onChange={(x) => set('weightKg', x === '' ? null : Number(x))}
            />
          </SimpleGrid>
          <TextInput label="Birthmark" value={s('birthmark')} onChange={(e) => set('birthmark', e.currentTarget.value)} maxLength={120} />
          <Select
            label="Health status"
            clearable
            data={HEALTH_STATUS}
            value={s('healthStatus') || null}
            onChange={(x) => set('healthStatus', x)}
          />
          <TextInput
            label="Health condition"
            value={s('healthCondition')}
            onChange={(e) => set('healthCondition', e.currentTarget.value)}
            maxLength={240}
          />
          <TextInput
            label="Ongoing treatment"
            value={s('ongoingTreatment')}
            onChange={(e) => set('ongoingTreatment', e.currentTarget.value)}
            maxLength={240}
          />
          <Checkbox
            label="Person with a disability"
            checked={!!value.disability}
            onChange={(e) => set('disability', e.currentTarget.checked)}
          />
          {value.disability ? (
            <TextInput
              label="Disability details"
              value={s('disabilityNote')}
              onChange={(e) => set('disabilityNote', e.currentTarget.value)}
              maxLength={240}
            />
          ) : null}
        </Stack>
      );
    case 'ethnicity':
      return (
        <Select
          label="Ethnicity"
          description="Optional, and visible to HR only. Religion is not recorded."
          searchable
          clearable
          data={withCurrent(ETHNICITIES, value.ethnicity)}
          value={value.ethnicity ? matchOption(ETHNICITIES, value.ethnicity) : null}
          onChange={(x) => set('ethnicity', x)}
        />
      );
    case 'skills':
      return (
        <Stack gap="md">
          <Text size="sm" fw={600}>
            Skills
          </Text>
          <ListEditor
            items={value.skills ?? []}
            onChange={(x) => set('skills', x)}
            max={30}
            addLabel="Add a skill"
            blank={{ name: '', level: null, note: '', fileId: null }}
            render={(x, up) => (
              <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs">
                <TextInput label="Skill" required value={x.name} onChange={(ev) => up('name', ev.currentTarget.value)} />
                <Select label="Skill level" clearable data={SKILL_LEVELS} value={x.level ?? null} onChange={(v) => up('level', v)} />
                <TextInput label="Note" value={x.note ?? ''} onChange={(ev) => up('note', ev.currentTarget.value)} />
                <RecordFileField employeeId={employeeId} value={x.fileId ?? null} onChange={(f) => up('fileId', f)} />
              </SimpleGrid>
            )}
          />
          <Text size="sm" fw={600}>
            Languages
          </Text>
          <ListEditor
            items={value.languages ?? []}
            onChange={(x) => set('languages', x)}
            max={15}
            addLabel="Add a language"
            blank={{ language: '', speaking: null, writing: null, motherTongue: false }}
            render={(x, up) => (
              <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs">
                <Autocomplete label="Language" required data={LANGUAGES} value={x.language} onChange={(v) => up('language', v)} />
                <Select label="Speaking" clearable data={SPEAKING} value={x.speaking ?? null} onChange={(v) => up('speaking', v)} />
                <Select label="Writing" clearable data={WRITING} value={x.writing ?? null} onChange={(v) => up('writing', v)} />
                <Checkbox
                  mt="lg"
                  label="Mother tongue"
                  checked={!!x.motherTongue}
                  onChange={(ev) => up('motherTongue', ev.currentTarget.checked)}
                />
              </SimpleGrid>
            )}
          />
        </Stack>
      );
    default:
      return BACKGROUND_SECTIONS.includes(section) ? (
        <BackgroundForm section={section} value={value} onChange={onChange} employeeId={employeeId} />
      ) : null;
  }
}

/**
 * The full employee profile, section by section. HR edits directly (bank and ID changes may need a second HR approval);
 * the employee asks for a change, optionally with proof, and HR approves it.
 */
export function ProfileSections({ employeeId, mode, onRequested }) {
  const [reveal, setReveal] = useState(false);
  const q = useQuery(() => people.profile(employeeId, reveal), [employeeId, reveal]);
  const [editing, setEditing] = useState(null);
  const [reason, setReason] = useState('');
  const [proof, setProof] = useState(null);
  const [busy, setBusy] = useState(false);
  const p = q.data?.profile;
  const pending = new Set((q.data?.pending ?? []).map((x) => x.section));

  if (q.error)
    return (
      <EmptyState title="We could not load the profile" hint={q.error} action={{ label: 'Try again', onClick: () => void q.reload() }} />
    );
  if (!p)
    return (
      <Stack gap="md">
        {ORDER.slice(0, 4).map((s) => (
          <Skeleton key={s} h={110} radius="md" />
        ))}
      </Stack>
    );

  const open = (section) => {
    setEditing({ section, value: initialValue(section, p) });
    setReason('');
    setProof(null);
  };
  const submit = async () => {
    if (!editing) return;
    setBusy(true);
    try {
      const value = toPayload(editing.section, editing.value);
      if (mode === 'hr') {
        const r = await people.saveSection(employeeId, editing.section, value);
        if (r.pending)
          toast.info(
            'Saved for approval. A different HR person must approve this change before it applies.',
            'Waiting for a second approval',
          );
        else
          toast.ok(r.changes?.length ? `${r.changes.length} ${r.changes.length === 1 ? 'change' : 'changes'} saved.` : 'Nothing changed.');
      } else {
        await people.requestChange({
          section: editing.section,
          value,
          ...(reason.trim() ? { reason: reason.trim() } : {}),
          ...(proof ? { proofFileId: proof.id } : {}),
        });
        toast.ok('HR will review your change. You will be notified when it is decided.', 'Change requested');
        onRequested?.();
      }
      setEditing(null);
      await q.reload();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Stack gap="md">
      {mode === 'hr' ? (
        <Group justify="space-between" wrap="wrap" gap="sm">
          <Group gap="xs" wrap="nowrap">
            <IconLock size={16} stroke={1.6} color="var(--hj-muted)" />
            <Text size="sm" c="dimmed">
              PAN, bank and ID numbers are encrypted and shown masked. Revealing them is logged.
            </Text>
          </Group>
          {!reveal ? (
            <Button size="xs" variant="default" leftSection={<IconEye {...ICON} />} onClick={() => setReveal(true)}>
              Reveal numbers
            </Button>
          ) : (
            <Button size="xs" variant="subtle" onClick={() => setReveal(false)}>
              Hide numbers
            </Button>
          )}
        </Group>
      ) : null}
      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md">
        {[...ORDER, ...(mode === 'hr' ? ['tax', 'retirement'] : [])]
          .filter((section) => p[section])
          .map((section) => (
            <Paper key={section} withBorder p="lg">
              <Group justify="space-between" mb="md" wrap="wrap" gap="xs" align="flex-start">
                <Group gap="xs" style={{ minWidth: 0 }}>
                  <Text fw={600} component="h3" fz="md" m={0}>
                    {SECTION_LABEL[section]}
                  </Text>
                  {pending.has(section) ? (
                    <Badge size="sm" variant="light" color="yellow">
                      Change waiting for approval
                    </Badge>
                  ) : null}
                </Group>
                <Button
                  size="compact-sm"
                  variant="subtle"
                  disabled={mode === 'self' && pending.has(section)}
                  leftSection={mode === 'hr' ? <IconPencil size={14} stroke={1.6} /> : <IconSend size={14} stroke={1.6} />}
                  onClick={() => open(section)}
                  aria-label={`${mode === 'hr' ? 'Edit' : 'Request a change to'} ${SECTION_LABEL[section].toLowerCase()}`}
                  style={{ flex: 'none' }}
                >
                  {mode === 'hr' ? 'Edit' : 'Request a change'}
                </Button>
              </Group>
              <SectionView section={section} p={p} status={q.data?.retirementStatus} employeeId={employeeId} />
            </Paper>
          ))}
      </SimpleGrid>

      <Drawer
        opened={!!editing}
        onClose={() => setEditing(null)}
        size="lg"
        title={editing ? `${mode === 'hr' ? 'Edit' : 'Request a change:'} ${SECTION_LABEL[editing.section].toLowerCase()}` : ''}
      >
        {editing ? (
          <Stack gap="md">
            {mode === 'self' ? (
              <Alert color="blue" variant="light">
                HR reviews every change before it is saved. Attach proof (for example a new citizenship or bank letter) to speed things up.
              </Alert>
            ) : null}
            <SectionForm
              section={editing.section}
              value={editing.value}
              onChange={(value) => setEditing({ ...editing, value })}
              masked={p}
              employeeId={employeeId}
            />
            {mode === 'self' ? (
              <>
                <Divider />
                <Textarea
                  label="Note for HR"
                  placeholder="Why is this changing?"
                  autosize
                  minRows={2}
                  maxLength={500}
                  value={reason}
                  onChange={(e) => setReason(e.currentTarget.value)}
                />
                <FileUpload purpose="profile_change" value={proof} onChange={setProof} label="Attach proof (PDF, photo or Word file)" />
              </>
            ) : null}
            <Group justify="flex-end" mt="sm">
              <Button variant="default" onClick={() => setEditing(null)}>
                Cancel
              </Button>
              <Button onClick={submit} loading={busy}>
                {mode === 'hr' ? 'Save' : 'Send to HR'}
              </Button>
            </Group>
          </Stack>
        ) : null}
      </Drawer>
    </Stack>
  );
}
