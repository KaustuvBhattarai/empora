/**
 * RigoHR's report names as starter views of the report builder (RP-13). Each preset is a builder definition, made for
 * today, that opens at /reports/builder?preset=<key> and runs at once; HR can then change it and save it.
 *
 * RIGO_RECORD_REPORTS maps each of RigoHR's 23 Employee Record Reports to where Empora answers it: a catalogue entry
 * (`report`), a preset (`preset`), or why there is none yet (`notNeeded`, `unused` at Hulas, or `waiting` for an item).
 */
import { adToBs, bsMonthBounds } from '@/lib/bs-calendar';

/** The BS month before today's, as AD bounds (RigoHR's Joining Records opens on last month). */
function lastBsMonth(today) {
  const b = adToBs(today);
  return b.month === 1 ? bsMonthBounds(b.year - 1, 12) : bsMonthBounds(b.year, b.month - 1);
}

const PLACE = ['department', 'branch', 'job_level', 'designation'];

export const REPORT_PRESETS = [
  {
    key: 'joining-records',
    title: 'Joining records',
    rigo: 'Employee Joining Records',
    desc: 'Who joined last month, with their appointment date, placement, level and type. Change the dates to see another period.',
    definition: (today) => {
      const m = lastBsMonth(today);
      return {
        dataset: 'employees',
        columns: ['emp_code', 'name', 'join_date', ...PLACE, 'employment_type', 'employee_status'],
        filters: [
          { column: 'join_date', op: 'gte', value: m.startAd },
          { column: 'join_date', op: 'lte', value: m.endAd },
        ],
        sort: { column: 'join_date', dir: 'asc' },
        scope: 'everyone',
        asOf: null,
      };
    },
  },
  {
    key: 'current-status',
    title: 'Current status',
    rigo: 'Current Status',
    desc: 'Everyone active with their level, job title, placement, employment type and years of service on a date.',
    definition: () => ({
      dataset: 'employees',
      columns: ['emp_code', 'name', ...PLACE, 'employment_type', 'join_date', 'service_years'],
      filters: [],
      sort: null,
      scope: 'current',
      asOf: null,
    }),
  },
  {
    key: 'promotion-evaluation',
    title: 'Promotion evaluation',
    rigo: 'Promotion Evaluation',
    desc: 'Level, job title, join date and years of service of everyone active, longest serving first.',
    definition: () => ({
      dataset: 'employees',
      columns: ['emp_code', 'name', ...PLACE, 'join_date', 'service_years', 'confirmed_on'],
      filters: [],
      sort: { column: 'service_years', dir: 'desc' },
      scope: 'current',
      asOf: null,
    }),
  },
  {
    key: 'branch-movement',
    title: 'Branch movement',
    rigo: 'Branch Movement',
    desc: 'Every move from one branch to another since Shrawan 1, with the days spent in each and the number of moves.',
    definition: () => ({
      dataset: 'transfers',
      columns: ['emp_code', 'name', 'date', 'from_value', 'to_value', 'days_from', 'days_to', 'transfers'],
      filters: [],
      sort: { column: 'date', dir: 'desc' },
      scope: 'everyone',
      asOf: null,
      window: null,
      by: 'branch',
    }),
  },
  {
    key: 'service-period',
    title: 'Service period for reviews',
    rigo: 'Service Period - PMS',
    desc: 'How long each person has been in each branch since Shrawan 1: from, to, days, and years, months and days. View by department or job status too.',
    definition: () => ({
      dataset: 'placements',
      columns: ['emp_code', 'name', 'value', 'start', 'end', 'days', 'period'],
      filters: [],
      sort: null,
      scope: 'current',
      asOf: null,
      window: null,
      by: 'branch',
    }),
  },
  {
    key: 'education-reviews',
    title: 'Education for reviews',
    rigo: 'Education Record - PMS',
    desc: 'Each qualification of everyone active: level, degree, institution and year, for performance reviews.',
    definition: () => ({
      dataset: 'education',
      columns: ['emp_code', 'name', 'department', 'branch', 'level', 'degree', 'field', 'institution', 'end_year'],
      filters: [],
      sort: null,
      scope: 'current',
      asOf: null,
    }),
  },
  {
    key: 'experience',
    title: 'Experience',
    rigo: 'Experience',
    desc: 'Earlier jobs of everyone active: organisation, job title there, dates and years.',
    definition: () => ({
      dataset: 'experience',
      columns: ['emp_code', 'name', 'department', 'organisation', 'job_title', 'from_date', 'to_date', 'years'],
      filters: [],
      sort: null,
      scope: 'current',
      asOf: null,
    }),
  },
  {
    key: 'family',
    title: 'Family',
    rigo: 'Family Report',
    desc: 'Family members of everyone active: relation, date of birth, occupation, dependants and nominees.',
    definition: () => ({
      dataset: 'family',
      columns: ['emp_code', 'name', 'department', 'member', 'relation', 'member_dob', 'occupation', 'dependent', 'nominee'],
      filters: [],
      sort: null,
      scope: 'current',
      asOf: null,
    }),
  },
];

export const presetByKey = (key) => REPORT_PRESETS.find((p) => p.key === key) ?? null;

/** RigoHR's catalogue names for the entries of the Reports page, so its search finds them. */
export const RIGO_NAMES = {
  statistics: 'Statistics',
  'headcount-on-date': 'Employee Count',
  completeness: 'Personal Records',
  licences: 'Additional Documents, Professional Licence Register',
  education: 'Education',
  'training-cost': 'Trainings',
  birthdays: 'Birthdays and Anniversaries',
  nominees: 'Nominee',
  emergency: 'Health and Emergency Contact',
  addresses: 'Address Report',
  attrition: 'Attrition',
};

/** What the catalogue search reads for an entry: its words, and the RigoHR name HR knows it by. */
export const catalogueText = (e) => `${e.title} ${e.desc} ${e.category} ${e.rigo ?? RIGO_NAMES[e.key] ?? ''}`.toLowerCase();

/** RigoHR's 23 Employee Record Reports and where Empora answers each (chapter 03, table A2). */
export const RIGO_RECORD_REPORTS = [
  { name: 'Statistics', report: 'statistics' },
  { name: 'Attrition', report: 'attrition' },
  { name: 'Promotion Evaluation', preset: 'promotion-evaluation' },
  { name: 'Personal Records', report: 'completeness' },
  { name: 'Branch Movement', preset: 'branch-movement' },
  { name: 'Additional Documents', report: 'licences' },
  { name: 'Employee Count', report: 'headcount-on-date' },
  { name: 'Religion and Ethnicity', notNeeded: 'Empora never records religion or ethnicity (RP-24)' },
  { name: 'Education', report: 'education' },
  { name: 'Trainings', report: 'training-cost', waiting: 'RP-19' },
  { name: 'Birthdays and Anniversaries', report: 'birthdays' },
  { name: 'Nominee', report: 'nominees' },
  { name: 'Health and Emergency Contact', report: 'emergency' },
  { name: 'Joining Records', preset: 'joining-records' },
  { name: 'Service Period - PMS', preset: 'service-period' },
  { name: 'Education Record - PMS', preset: 'education-reviews' },
  { name: 'Reference', waiting: 'RP-18' },
  { name: 'Experience', preset: 'experience' },
  { name: 'Legacy Performance Scores', waiting: 'RP-22' },
  { name: 'Address Report', report: 'addresses' },
  { name: 'Professional Licence Register', report: 'licences', unused: true },
  { name: 'Current Status', preset: 'current-status' },
  { name: 'Family Report', preset: 'family' },
];
