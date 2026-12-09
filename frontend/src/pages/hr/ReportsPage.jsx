import {
  Badge,
  Box,
  Button,
  Chip,
  Group,
  Modal,
  MultiSelect,
  NumberInput,
  Paper,
  Select,
  Stack,
  Text,
  TextInput,
  ThemeIcon,
} from '@mantine/core';
import {
  IconAddressBook,
  IconAlertTriangle,
  IconBeach,
  IconBook,
  IconCake,
  IconCalendarEvent,
  IconCalendarStats,
  IconCertificate,
  IconChartBar,
  IconChartLine,
  IconFileCheck,
  IconFileSearch,
  IconClockHour4,
  IconClockPlus,
  IconCoffee,
  IconDeviceDesktop,
  IconDownload,
  IconEye,
  IconFingerprint,
  IconHeartbeat,
  IconHome,
  IconHourglass,
  IconListCheck,
  IconMapPin,
  IconReceiptRefund,
  IconSchool,
  IconSearch,
  IconSend,
  IconUserPlus,
  IconUsers,
  IconUsersGroup,
  IconCash,
  IconArrowRight,
} from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { catalog } from '../../api/catalog';
import { get } from '../../api/client';
import { BsMonthPicker, DateField } from '../../components/BsDatePicker';
import { EmployeePicker } from '../../components/EmployeePicker';
import { EmptyState } from '../../components/EmptyState';
import { PageHeader } from '../../components/PageHeader';
import { ReportTable } from '../../components/ReportTable';
import { useFeatures } from '../../lib/features';
import { BS_MONTH_NAMES_EN } from '@/lib/bs-calendar';
import { addDays, safeAdToBs, todayNpt } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useUrlFilters } from '../../lib/useUrlFilters';
import { defaultShown, remindSummary, visibleColumns } from './reportChecks';
import { findPerson } from './reportFilters';
import { REPORT_PRESETS, catalogueText } from './reportPresets';

const CATEGORIES = ['Attendance', 'Leave', 'Payroll', 'People', 'Time', 'Expenses', 'Hiring', 'Learning'];

/** Rigo's Overtime Summary choices: by OT date or by payroll period; posted or not. */
const OT_VIEWS = [
  { value: 'date', label: 'OT date' },
  { value: 'period', label: 'Payroll period' },
];
const OT_POSTED = [
  { value: 'all', label: 'All' },
  { value: 'posted', label: 'Posted' },
  { value: 'not_posted', label: 'Not posted' },
];

/** What a viewable report asks for before it runs. */
const ico = (I) => <I size={18} stroke={1.6} />;
const people = (name) => `/reports/people/${name}`;
const preset = (key) => `/reports/builder?preset=${key}`;

/** RigoHR's Event and Period choices on Employee Birthdays and Anniversaries, in its own words. */
// RigoHR's "New join" on Personal Records and Additional Documents.
const JOINED = [
  { value: '7', label: 'In the last 7 days' },
  { value: '30', label: 'In the last 30 days' },
  { value: '90', label: 'In the last 90 days' },
];
const DOCUMENT_GAPS = [{ value: 'true', label: 'Missing a required document' }];
// RigoHR's Nominee report: nominees added, people with none, or both.
const NOMINEE_FILTER = [
  { value: 'added', label: 'Added' },
  { value: 'missing', label: 'Not added' },
  { value: 'all', label: 'All' },
];

/** RigoHR's Event and Period choices on Employee Birthdays and Anniversaries, in its own words. */
const BIRTHDAY_EVENTS = [
  { value: 'all', label: 'All events' },
  { value: 'birthday', label: 'Birthday' },
  { value: 'anniversary', label: 'Work Anniversary' },
];
const BIRTHDAY_PERIODS = [
  { value: 'today', label: 'Today' },
  { value: 'tomorrow', label: 'Tomorrow' },
  { value: 'next7', label: 'Next 7 Days' },
  { value: 'next30', label: 'Next 30 Days' },
  { value: 'year', label: 'This Year' },
  { value: 'month', label: 'Specific Month' },
];
const BS_MONTHS = BS_MONTH_NAMES_EN.map((name, i) => ({ value: String(i + 1), label: name }));
const THIS_BS_MONTH = String(safeAdToBs(todayNpt())?.month ?? 1);

/** The breaks endpoint's rows as a report table (the CSV comes from the same endpoint with format=csv). */
function breaksTable(r) {
  return {
    columns: [
      { key: 'emp_code', header: 'Employee code' },
      { key: 'name_en', header: 'Name' },
      { key: 'local_date', header: 'Date', type: 'date' },
      { key: 'kind', header: 'Break' },
      { key: 'paid', header: 'Paid', type: 'bool' },
      { key: 'started_at', header: 'Start', type: 'time' },
      { key: 'ended_at', header: 'End', type: 'time' },
      { key: 'minutes', header: 'Minutes', type: 'number' },
      { key: 'max_min', header: 'Limit (min)', type: 'number' },
      { key: 'over_limit', header: 'Over limit', type: 'bool' },
    ],
    rows: r.breaks ?? [],
  };
}

/** The field visits endpoint's rows as a report table. */
function visitsTable(r) {
  return {
    columns: [
      { key: 'emp_code', header: 'Employee code' },
      { key: 'name_en', header: 'Name' },
      { key: 'local_date', header: 'Date', type: 'date' },
      { key: 'place', header: 'Place' },
      { key: 'purpose', header: 'Purpose' },
      { key: 'started_at', header: 'Arrived', type: 'time' },
      { key: 'ended_at', header: 'Left', type: 'time' },
      { key: 'minutes', header: 'Minutes', type: 'number' },
      { key: 'outcome', header: 'Outcome' },
    ],
    rows: r.visits ?? [],
  };
}

export default function ReportsPage() {
  const { on } = useFeatures();
  // Search, category and the open report are in the URL (report=daily opens that report), so a link can open one.
  const [filters, setFilters] = useUrlFilters({ q: '', cat: 'all', report: '' });
  const { q, cat } = filters;
  const setQ = (v) => setFilters({ q: v });
  const setCat = (v) => setFilters({ cat: v });

  const bsYearNow = safeAdToBs(todayNpt())?.year ?? 2083;
  // The leave year runs Shrawan (month 4) to Ashadh; it is named by the BS year it starts in.
  const bsNow = safeAdToBs(todayNpt());
  const leaveYearNow = bsNow ? (bsNow.month >= 4 ? bsNow.year : bsNow.year - 1) : 2083;
  const entries = [
    // Attendance: each opens on screen, filtered by branch and department where the rows belong to people, and
    // downloads the same view as CSV (05 §6.2 #17).
    {
      key: 'register',
      category: 'Attendance',
      icon: ico(IconCalendarStats),
      title: 'Monthly attendance register',
      desc: 'One row per employee per day with arrival, departure, hours, overtime, leave and breaks. Ready for a labour inspection.',
      table: { path: '/reports/register', params: [{ kind: 'month' }, { kind: 'placement' }], file: 'register', manual: true },
    },
    {
      // RigoHR's Attendance Deduction (AT-5): this month's (CM) and the previous month's carried (PM) absences and
      // leave without pay, with their dates; the total is the pay run's loss of pay.
      key: 'attendance-deduction',
      category: 'Attendance',
      icon: ico(IconCalendarStats),
      title: 'Attendance deductions',
      desc: 'Absent and unpaid leave days deducted from pay in a month: this month and carried from the last, with dates.',
      table: { path: '/reports/attendance-deduction', params: [{ kind: 'month' }, { kind: 'placement' }], file: 'attendance-deduction' },
    },
    {
      // RigoHR's Workday Summary (LV-14): the days of a period shared out as weekly offs, holidays, absent, travel, worked
      // and leave; "Leavewise" adds a column per leave type.
      key: 'workday-summary',
      category: 'Attendance',
      icon: ico(IconCalendarStats),
      title: 'Workday summary',
      desc: 'Total days, weekly offs, public holidays, absent, on travel, days worked and the percentage, paid and unpaid leave for each employee.',
      table: {
        path: '/reports/workday-summary',
        params: [
          { kind: 'range' },
          {
            kind: 'select',
            key: 'view',
            label: 'View',
            def: 'summary',
            options: [
              { value: 'summary', label: 'Summary' },
              { value: 'leavewise', label: 'Leavewise detail' },
            ],
          },
          { kind: 'placement' },
        ],
        file: 'workday-summary',
      },
    },
    {
      key: 'daily',
      category: 'Attendance',
      icon: ico(IconCalendarEvent),
      title: 'Daily attendance',
      desc: 'Status, clock-in and clock-out, late minutes and overtime for every active employee on one day.',
      table: { path: '/reports/daily', params: [{ kind: 'date', key: 'date', label: 'Day' }, { kind: 'placement' }], file: 'daily' },
    },
    {
      // Rigo's Overtime Summary › Overtime Details (PP-24): by OT date or by the payroll month that paid it.
      key: 'ot',
      category: 'Attendance',
      icon: ico(IconClockPlus),
      title: 'Overtime details',
      desc: 'Each overtime day with its type, detected and approved hours, whether it is posted to pay, the payroll month and the amount.',
      table: {
        path: '/reports/ot',
        params: [
          { kind: 'select', key: 'view', label: 'By', def: 'date', options: OT_VIEWS },
          { kind: 'range', when: (v) => v.view !== 'period' },
          { kind: 'month', when: (v) => v.view === 'period' },
          { kind: 'select', key: 'posted', label: 'Posted', def: 'all', options: OT_POSTED },
          { kind: 'placement' },
        ],
        file: 'overtime',
      },
    },
    {
      // Rigo's Overtime Summary › Summary (PP-24): employees, hours and amount by month, branch and department.
      key: 'ot-summary',
      category: 'Attendance',
      icon: ico(IconChartBar),
      title: 'Overtime summary',
      desc: 'Employees, overtime hours and the amount paid, by month, branch and department for a year.',
      table: {
        path: '/reports/ot-summary',
        params: [
          { kind: 'select', key: 'view', label: 'Month by', def: 'period', options: [...OT_VIEWS].reverse() },
          { kind: 'days', key: 'bsYear', label: 'Year (BS)', def: bsYearNow, max: 2200 },
          { kind: 'placement' },
        ],
        file: 'overtime-summary',
      },
    },
    {
      key: 'late',
      category: 'Attendance',
      icon: ico(IconClockHour4),
      title: 'Late arrivals and early exits',
      desc: 'Count and minutes per employee across the date range.',
      table: { path: '/reports/late-early', params: [{ kind: 'range' }, { kind: 'placement' }], file: 'late-early' },
    },
    {
      key: 'exceptions',
      category: 'Attendance',
      icon: ico(IconAlertTriangle),
      title: 'Exceptions summary',
      desc: 'Missing punches, absences, late arrivals and overtime flags per day.',
      table: { path: '/reports/exceptions-summary', params: [{ kind: 'range' }, { kind: 'placement' }], file: 'exceptions' },
    },
    {
      key: 'breaks',
      category: 'Attendance',
      icon: ico(IconCoffee),
      title: 'Breaks',
      feature: 'field',
      desc: 'Every break with its type, start, end, minutes and whether it ran over the limit (up to 92 days).',
      table: { path: '/field/breaks', params: [{ kind: 'range' }], file: 'breaks', transform: breaksTable },
    },
    {
      key: 'visits',
      category: 'Attendance',
      icon: ico(IconMapPin),
      title: 'Field visits',
      feature: 'field',
      desc: 'Client and site visits with place, purpose, arrival, departure and outcome (up to 92 days; the CSV adds the location).',
      table: { path: '/field/visits', params: [{ kind: 'range' }], file: 'field-visits', transform: visitsTable },
    },
    {
      key: 'devices',
      category: 'Attendance',
      icon: ico(IconDeviceDesktop),
      title: 'Device health',
      desc: 'Last seen, firmware, punches today and offline status for each terminal.',
      table: { path: '/reports/devices', params: [{ kind: 'placement', unit: false }], file: 'devices' },
    },
    {
      key: 'punches',
      category: 'Attendance',
      icon: ico(IconFingerprint),
      title: 'Punch audit for one employee',
      desc: 'Every raw punch with its device, source and any corrections that replaced it.',
      table: { path: '/reports/punch-audit', params: [{ kind: 'employee', key: 'employeeId' }, { kind: 'range' }], file: 'punches' },
    },
    // Leave
    {
      key: 'leave',
      category: 'Leave',
      icon: ico(IconBeach),
      title: 'Leave balances and liability',
      desc: 'Balance per leave type, with encashment liability at current basic pay.',
      table: { path: '/reports/leave-balances', params: [{ kind: 'placement' }], file: 'leave-balances' },
    },
    // RigoHR's Monthly and Annual Leave Balances, Leave Adjustment Report and Leave Logs (LV-13), from the leave ledger.
    {
      key: 'leave-monthly',
      category: 'Leave',
      icon: ico(IconBeach),
      title: 'Monthly leave balances',
      desc: 'Opening, added, used, adjusted, lapsed, encashed and closing leave for each employee and type in a BS month.',
      table: { path: '/reports/leave-monthly', params: [{ kind: 'month' }, { kind: 'placement' }], file: 'leave-monthly' },
    },
    {
      key: 'leave-annual',
      category: 'Leave',
      icon: ico(IconBeach),
      title: 'Annual leave balances',
      desc: 'The same for a leave year (Shrawan to Ashadh), with the balance carried forward at its end.',
      table: {
        path: '/reports/leave-annual',
        params: [
          { kind: 'days', key: 'leaveYear', label: 'Leave year (BS year it starts)', def: leaveYearNow, max: 2200 },
          { kind: 'placement' },
        ],
        file: 'leave-annual',
      },
    },
    {
      key: 'leave-adjustments',
      category: 'Leave',
      icon: ico(IconBeach),
      title: 'Leave adjustment report',
      desc: 'Each balance HR adjusted in a period, with the balance before, the adjustment, the balance after, the reason and who entered it.',
      table: { path: '/reports/leave-adjustments', params: [{ kind: 'range' }, { kind: 'placement' }], file: 'leave-adjustments' },
    },
    {
      key: 'leave-log',
      category: 'Leave',
      icon: ico(IconBeach),
      title: 'Leave logs',
      desc: 'Every approved leave, and compensatory leave added, over a period, with the days it covers.',
      table: { path: '/reports/leave-log', params: [{ kind: 'range' }, { kind: 'placement' }], file: 'leave-log' },
    },
    // Payroll
    {
      key: 'salary-sheet',
      category: 'Payroll',
      icon: ico(IconCash),
      title: 'Salary sheet and SSF sheet',
      desc: 'Every pay run has its salary sheet (on screen, Excel and print) and its SSF contribution sheet.',
      link: { to: '/payroll', label: 'Open pay runs' },
    },
    // People
    {
      key: 'headcount-on-date',
      category: 'People',
      icon: ico(IconUsers),
      title: 'Headcount on a date',
      desc: 'People employed on any date, by branch, department, employment type and gender.',
      table: {
        path: people('headcount-on-date'),
        params: [{ kind: 'date', key: 'date', label: 'On' }, { kind: 'placement' }],
        file: 'headcount',
      },
    },
    {
      key: 'statistics',
      category: 'People',
      icon: ico(IconChartBar),
      title: 'Workforce statistics',
      desc: 'Age, length of service, gender, marital status and where people come from.',
      table: { path: people('statistics'), params: [{ kind: 'placement', status: true }], file: 'people-statistics' },
    },
    {
      key: 'joiners-leavers',
      category: 'People',
      icon: ico(IconUserPlus),
      title: 'Joiners and leavers',
      desc: 'Everyone who joined or left in a period, with their department and the reason for leaving.',
      table: { path: people('joiners-leavers'), params: [{ kind: 'range' }, { kind: 'placement' }], file: 'joiners-leavers' },
    },
    {
      key: 'birthdays',
      category: 'People',
      icon: ico(IconCake),
      title: 'Birthdays and work anniversaries',
      desc: 'Who has a birthday or a work anniversary in the coming days.',
      table: {
        path: people('birthdays-anniversaries'),
        // RigoHR's Employee Birthdays and Anniversaries: Event and Period (Specific Month asks for the BS month).
        params: [
          { kind: 'select', key: 'occasion', label: 'Event', def: 'all', options: BIRTHDAY_EVENTS },
          { kind: 'select', key: 'period', label: 'Period', def: 'next30', options: BIRTHDAY_PERIODS },
          { kind: 'select', key: 'month', label: 'Month', def: THIS_BS_MONTH, options: BS_MONTHS, when: (v) => v.period === 'month' },
          { kind: 'placement', unit: false },
        ],
        file: 'birthdays-anniversaries',
      },
    },
    {
      key: 'nominees',
      category: 'People',
      icon: ico(IconUsersGroup),
      title: 'Nominees',
      desc: 'Nominees for SSF, gratuity and insurance, with their share and address. Choose Not added to chase the missing ones.',
      table: {
        path: people('nominees'),
        params: [
          { kind: 'select', key: 'nominee', label: 'Nominee', def: 'added', options: NOMINEE_FILTER },
          { kind: 'placement', status: true },
        ],
        file: 'nominees',
      },
    },
    {
      key: 'emergency',
      category: 'People',
      icon: ico(IconHeartbeat),
      title: 'Emergency contacts',
      desc: 'Who to call for each employee, with blood group.',
      table: { path: people('emergency-contacts'), params: [{ kind: 'placement', status: true }], file: 'emergency-contacts' },
    },
    {
      key: 'addresses',
      category: 'People',
      icon: ico(IconHome),
      title: 'Addresses',
      desc: 'Permanent and temporary addresses with province and district.',
      table: { path: people('addresses'), params: [{ kind: 'placement', status: true }], file: 'addresses' },
    },
    {
      key: 'education',
      category: 'People',
      icon: ico(IconSchool),
      title: 'Education',
      desc: 'Every qualification on file: level, degree, institution and year.',
      table: { path: people('education'), params: [{ kind: 'placement', status: true }], file: 'education' },
    },
    {
      key: 'references',
      category: 'People',
      icon: ico(IconAddressBook),
      title: 'References',
      desc: 'Referees each employee gave, with their organisation, position and contacts.',
      link: { to: '/reports/references', label: 'Open references' },
    },
    {
      key: 'licences',
      category: 'People',
      icon: ico(IconCertificate),
      title: 'Licence and document register',
      desc: 'Passports, driving licences, citizenship and documents with an expiry date. Numbers are never shown.',
      table: {
        path: people('licence-register'),
        params: [
          { kind: 'days', key: 'withinDays', label: 'Expiring within (days)', max: 3650, def: 90 },
          { kind: 'placement', status: true },
        ],
        file: 'licence-register',
      },
    },
    {
      key: 'completeness',
      category: 'People',
      icon: ico(IconListCheck),
      title: 'Record completeness',
      desc: 'How complete each employee record is and what is missing, least complete first.',
      table: {
        path: people('record-completeness'),
        params: [
          { kind: 'select', key: 'joinedWithinDays', label: 'Joined', placeholder: 'Any time', options: JOINED, clearable: true },
          { kind: 'placement', status: true },
        ],
        file: 'record-completeness',
        checks: 'records',
      },
    },
    {
      key: 'document-checklist',
      category: 'People',
      icon: ico(IconFileCheck),
      title: 'Document checklist',
      desc: 'Which documents each person has on file: verified, waiting for HR, expired or missing, required ones first. Remind people of what is missing.',
      rigo: 'Additional Documents',
      table: {
        path: people('document-checklist'),
        params: [
          { kind: 'select', key: 'missing', label: 'Show', placeholder: 'Everyone', options: DOCUMENT_GAPS, clearable: true },
          { kind: 'select', key: 'joinedWithinDays', label: 'Joined', placeholder: 'Any time', options: JOINED, clearable: true },
          { kind: 'placement', status: true },
        ],
        file: 'document-checklist',
        checks: 'documents',
      },
    },
    // RigoHR's report names as starter views of the builder (RP-13): they open filled in and run.
    ...REPORT_PRESETS.map((p) => ({
      key: `preset-${p.key}`,
      category: 'People',
      icon: ico(IconFileSearch),
      title: p.title,
      desc: p.desc,
      rigo: p.rigo,
      link: { to: preset(p.key), label: 'Open' },
    })),
    {
      key: 'attrition',
      category: 'People',
      icon: ico(IconChartLine),
      title: 'Attrition',
      desc: 'Leavers by month, voluntary and involuntary, and the attrition rate, in Insights.',
      link: { to: '/insights', label: 'Open insights' },
    },
    {
      key: 'directory',
      category: 'People',
      icon: ico(IconAddressBook),
      title: 'Your own report',
      desc: 'Pick the columns, filters and sort you need from employees, education, family, previous jobs, career events or leave balances.',
      link: { to: '/reports/builder', label: 'Build a report' },
    },
    // Time
    {
      key: 'time',
      category: 'Time',
      icon: ico(IconHourglass),
      title: 'Hours by project, client, person or activity',
      feature: 'time',
      desc: 'Tracked hours, billable hours and amount, and budget used.',
      table: {
        path: '/time/reports/summary',
        params: [
          { kind: 'range' },
          {
            kind: 'select',
            key: 'groupBy',
            label: 'Group by',
            def: 'project',
            options: [
              { value: 'project', label: 'Project' },
              { value: 'client', label: 'Client' },
              { value: 'employee', label: 'Person' },
              { value: 'activity', label: 'Activity' },
              { value: 'day', label: 'Day' },
            ],
          },
        ],
        file: 'time',
      },
    },
    // Expenses
    {
      key: 'spend',
      category: 'Expenses',
      icon: ico(IconReceiptRefund),
      title: 'Expense spend',
      feature: 'expenses',
      desc: 'Approved claim amounts by category, department, month or person.',
      table: {
        path: '/expenses/reports/spend',
        params: [
          { kind: 'range' },
          {
            kind: 'select',
            key: 'groupBy',
            label: 'Group by',
            def: 'category',
            options: [
              { value: 'category', label: 'Category' },
              { value: 'department', label: 'Department' },
              { value: 'month', label: 'Month' },
              { value: 'employee', label: 'Person' },
            ],
          },
        ],
        file: 'expense-spend',
      },
    },
    {
      key: 'advances',
      category: 'Expenses',
      icon: ico(IconReceiptRefund),
      title: 'Outstanding travel advances',
      feature: 'expenses',
      desc: 'Advances paid for trips that are not settled yet.',
      table: { path: '/expenses/reports/advances', params: [], file: 'travel-advances' },
    },
    {
      key: 'pending-pay',
      category: 'Expenses',
      icon: ico(IconReceiptRefund),
      title: 'Claims waiting for payment',
      feature: 'expenses',
      desc: 'Approved claims and settlements not yet paid through payroll.',
      table: { path: '/expenses/reports/pending-payment', params: [], file: 'expenses-pending-payment' },
    },
    // Hiring and learning
    {
      key: 'hiring',
      category: 'Hiring',
      icon: ico(IconUserPlus),
      title: 'Hiring funnel and time to hire',
      feature: 'hiring',
      desc: 'Applications reaching each stage per job, time to hire and where candidates come from.',
      link: { to: '/hiring', label: 'Open hiring' },
    },
    {
      key: 'training-cost',
      category: 'Learning',
      icon: ico(IconBook),
      title: 'Training cost and certificates',
      feature: 'learning',
      desc: 'Training spend by course and department, completions and certificates about to expire.',
      link: { to: '/performance/learning', label: 'Open learning' },
    },
  ];

  const visible = entries.filter((e) => on(e.feature));
  const open = visible.find((e) => e.key === filters.report && e.table) ?? null;
  const setOpen = (r) => setFilters({ report: r ? r.key : '' });
  const needle = q.trim().toLowerCase();
  const shown = visible.filter((e) => (cat === 'all' || e.category === cat) && (!needle || catalogueText(e).includes(needle)));
  const counts = useMemo(
    () => Object.fromEntries(CATEGORIES.map((c) => [c, visible.filter((e) => e.category === c).length])),
    [visible.length], // eslint-disable-line react-hooks/exhaustive-deps -- the counts change only when the number does
  );

  return (
    <Stack gap="md">
      <PageHeader
        title="Reports"
        subtitle="Every report opens on screen or downloads as a CSV file for Excel. Dates are in Bikram Sambat."
      />
      <Group gap="sm" wrap="wrap" align="center">
        <TextInput
          leftSection={<IconSearch size={16} stroke={1.6} />}
          data-list-search
          aria-keyshortcuts="/"
          placeholder="Search reports"
          value={q}
          onChange={(e) => setQ(e.currentTarget.value)}
          w={{ base: '100%', sm: 280 }}
          aria-label="Search reports"
        />
        <Chip.Group value={cat} onChange={(v) => setCat(v)}>
          <Group gap={6} wrap="wrap">
            <Chip value="all" size="sm" variant="light">
              All
            </Chip>
            {CATEGORIES.filter((c) => counts[c]).map((c) => (
              <Chip key={c} value={c} size="sm" variant="light">
                {c}
              </Chip>
            ))}
          </Group>
        </Chip.Group>
      </Group>
      {shown.length === 0 ? (
        <EmptyState
          title={`No report matches “${q}”`}
          hint="Try another word, or show every category."
          action={{ label: 'Clear the search', onClick: () => setFilters({ q: '', cat: 'all' }) }}
        />
      ) : null}
      {CATEGORIES.filter((c) => shown.some((e) => e.category === c)).map((c) => (
        <Paper withBorder key={c}>
          <Box px="lg" py="sm" style={{ borderBottom: '1px solid var(--hj-line-soft)' }}>
            <Text fw={600} size="sm">
              {c}
            </Text>
          </Box>
          {shown
            .filter((e) => e.category === c)
            .map((r, i) => (
              <Box key={r.key} px="lg" py="md" style={i > 0 ? { borderTop: '1px solid var(--hj-line-soft)' } : undefined}>
                <Group justify="space-between" align="flex-start" wrap="wrap" gap="md">
                  <Group align="flex-start" gap="md" wrap="nowrap" style={{ flex: '1 1 420px', minWidth: 0 }}>
                    <ThemeIcon variant="light" color="gray" size={36} radius="md">
                      {r.icon}
                    </ThemeIcon>
                    <Stack gap={8} style={{ minWidth: 0, flex: 1 }}>
                      <div>
                        <Text fw={500} size="sm">
                          {r.title}
                        </Text>
                        <Text size="sm" c="dimmed">
                          {r.desc}
                        </Text>
                      </div>
                    </Stack>
                  </Group>
                  {r.table ? (
                    <Button
                      variant="default"
                      leftSection={<IconEye size={16} stroke={1.6} />}
                      onClick={() => setOpen(r)}
                      aria-label={`View or export ${r.title}`}
                    >
                      View or export
                    </Button>
                  ) : null}
                  {r.link ? (
                    <Button variant="subtle" component={Link} to={r.link.to} rightSection={<IconArrowRight size={16} stroke={1.6} />}>
                      {r.link.label}
                    </Button>
                  ) : null}
                </Group>
              </Box>
            ))}
        </Paper>
      ))}
      {open?.table ? <TableReportModal key={open.key} title={open.title} spec={open.table} onClose={() => setOpen(null)} /> : null}
    </Stack>
  );
}

/** Rows drawn on screen at most; the CSV always has every row. */
const SCREEN_ROWS = 1000;

/** A report on screen: its own inputs, branch/department/status filters, the table and a CSV download of the same view. */
function TableReportModal({ title, spec, onClose }) {
  const today = todayNpt();
  const init = {};
  for (const p of spec.params) {
    if (p.kind === 'date') init[p.key] = today;
    if (p.kind === 'range') {
      init.from = addDays(today, -30);
      init.to = today;
    }
    if (p.kind === 'days') init[p.key] = String(p.def);
    if (p.kind === 'select') init[p.key] = p.def;
    if (p.kind === 'placement' && p.status) init.status = 'active';
    if (p.kind === 'month') {
      const bs = safeAdToBs(today);
      init.bsYear = String(bs?.year ?? 2083);
      init.bsMonth = String(bs?.month ?? 1);
    }
  }
  const [vals, setVals] = useState(init);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [lookups, setLookups] = useState({ branches: [], units: [] });
  // RigoHR's filter bar on the People reports: level, job title, unit and job status, each any of several.
  const [people, setPeople] = useState({ levels: [], designations: [], units: [], jobStatuses: [], jobFamilies: [] });
  const [needle, setNeedle] = useState('');
  // The record and document checklists: which check columns show, the rows picked for a reminder.
  const [shown, setShown] = useState(null);
  const [picked, setPicked] = useState(new Set());
  const [reminding, setReminding] = useState(false);
  const set = (k, v) =>
    setVals((s) => {
      const n = { ...s };
      if (v) n[k] = v;
      else delete n[k];
      return n;
    });
  const placement = spec.params.find((p) => p.kind === 'placement');
  const peopleFilters = !!placement && spec.path.startsWith('/reports/people/');

  // A report that needs a choice first (an employee), or a large one (a month's register), runs when asked.
  const missing = spec.params.some((p) => p.kind === 'employee' && !vals[p.key]);
  const [asked, setAsked] = useState(!spec.manual);
  const ready = asked && !missing;

  useEffect(() => {
    if (!placement) return;
    get('/people/structure')
      .then((r) =>
        setLookups({
          branches: r.branches.map((b) => ({ value: b.id, label: b.name_en })),
          units: r.units.map((u) => ({ value: u.id, label: u.name_en })),
        }),
      )
      .catch(() => undefined);
    if (peopleFilters)
      catalog
        .peopleOptions()
        .then(setPeople)
        .catch(() => undefined);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const key = JSON.stringify(vals);
  useEffect(() => {
    if (!ready) return undefined;
    let alive = true;
    setLoading(true);
    catalog
      .table(spec.path, vals)
      .then((r) => {
        if (alive) setData(spec.transform ? spec.transform(r) : r);
      })
      .catch((e) => {
        if (alive) {
          setData(null);
          toast.err(e, 'Could not run the report');
        }
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [key, ready]); // eslint-disable-line react-hooks/exhaustive-deps
  // "Find a person" narrows the rows already loaded; the CSV keeps the filters above, not the search.
  const found = findPerson(data?.rows ?? [], needle);
  const total = found.length;
  const rows = total > SCREEN_ROWS ? found.slice(0, SCREEN_ROWS) : found;
  const checks = spec.checks ? (data?.checks ?? []) : [];
  const shownChecks = shown ?? defaultShown(checks);
  const columns = spec.checks ? visibleColumns(data?.columns, checks, shownChecks) : (data?.columns ?? []);
  const remindTo = async (ids) => {
    setReminding(true);
    try {
      const items = checks.filter((c) => shownChecks.includes(c.key)).map((c) => c.id);
      const r = await catalog.remind({ employeeIds: ids, kind: spec.checks, items });
      toast.ok(remindSummary(r));
      setPicked(new Set());
    } catch (e) {
      toast.err(e, 'Could not send the reminder');
    } finally {
      setReminding(false);
    }
  };

  return (
    <Modal opened onClose={onClose} title={<Text fw={600}>{title}</Text>} size="min(1200px, 96vw)">
      <Stack gap="md">
        <Group gap="sm" wrap="wrap" align="flex-end">
          {spec.params.map((p) => {
            // A choice that only applies with another (the month of "Specific Month").
            if (p.when && !p.when(vals)) return null;
            switch (p.kind) {
              case 'date':
                return <DateField key={p.key} label={p.label} value={vals[p.key] ?? null} onChange={(v) => set(p.key, v)} w={170} />;
              case 'range':
                return (
                  <Group key="range" gap="xs" align="flex-end" wrap="wrap">
                    <DateField
                      label="From"
                      value={vals.from ?? null}
                      onChange={(v) => set('from', v)}
                      w={170}
                      {...(vals.to ? { maxDate: vals.to } : {})}
                    />
                    <DateField
                      label="To"
                      value={vals.to ?? null}
                      onChange={(v) => set('to', v)}
                      w={170}
                      {...(vals.from ? { minDate: vals.from } : {})}
                    />
                  </Group>
                );
              case 'days':
                return (
                  <NumberInput
                    key={p.key}
                    label={p.label}
                    value={Number(vals[p.key] ?? p.def)}
                    min={1}
                    max={p.max}
                    w={170}
                    onChange={(v) => set(p.key, v === '' ? String(p.def) : String(Math.min(p.max, Math.max(1, Number(v)))))}
                  />
                );
              case 'select':
                return (
                  <Select
                    key={p.key}
                    label={p.label}
                    data={p.options}
                    value={vals[p.key] ?? p.def ?? null}
                    onChange={(v) => set(p.key, v ?? p.def)}
                    w={p.clearable ? 210 : 170}
                    placeholder={p.placeholder}
                    clearable={!!p.clearable}
                    allowDeselect={!!p.clearable}
                  />
                );
              case 'month':
                return (
                  <BsMonthPicker
                    key="month"
                    label="Month"
                    value={{ year: Number(vals.bsYear), month: Number(vals.bsMonth) }}
                    onChange={(v) => setVals((x) => ({ ...x, bsYear: String(v.year), bsMonth: String(v.month) }))}
                  />
                );
              case 'employee':
                return (
                  <EmployeePicker
                    key={p.key}
                    label="Employee"
                    status="all"
                    value={vals[p.key] ?? null}
                    onChange={(v) => set(p.key, v)}
                    w={{ base: '100%', sm: 320 }}
                  />
                );
              case 'placement':
                return (
                  <Group key="placement" gap="sm" align="flex-end" wrap="wrap">
                    <Select
                      label="Branch"
                      placeholder="All branches"
                      data={lookups.branches}
                      value={vals.branchId ?? null}
                      onChange={(v) => set('branchId', v)}
                      clearable
                      searchable
                      w={190}
                    />
                    {p.unit === false ? null : (
                      <Select
                        label="Department"
                        placeholder="All departments"
                        data={lookups.units}
                        value={vals.orgUnitId ?? null}
                        onChange={(v) => set('orgUnitId', v)}
                        clearable
                        searchable
                        w={210}
                      />
                    )}
                    {peopleFilters
                      ? [
                          ['jobLevel', 'Level', 'All levels', people.levels],
                          ['designation', 'Job title', 'All job titles', people.designations],
                          ['businessUnit', 'Unit', 'All units', people.units],
                          [
                            'jobFamilyId',
                            'Job family',
                            'Any job family',
                            (people.jobFamilies ?? []).map((j) => ({ value: j.id, label: j.name })),
                          ],
                          [
                            'workerCategoryId',
                            'Job status',
                            'Any job status',
                            people.jobStatuses.map((j) => ({ value: j.id, label: j.name })),
                          ],
                        ].map(([k, label, all, data]) => (
                          <MultiSelect
                            key={k}
                            label={label}
                            placeholder={vals[k]?.length ? undefined : all}
                            data={data}
                            value={vals[k] ?? []}
                            onChange={(v) => set(k, v.length ? v : null)}
                            clearable
                            searchable
                            w={200}
                          />
                        ))
                      : null}
                    {p.status ? (
                      <Select
                        label="Scope"
                        data={[
                          { value: 'active', label: 'Active' },
                          { value: 'exited', label: 'Retired' },
                          { value: 'all', label: 'All' },
                        ]}
                        value={vals.status ?? 'active'}
                        onChange={(v) => set('status', v ?? 'active')}
                        allowDeselect={false}
                        w={140}
                      />
                    ) : null}
                  </Group>
                );
            }
            return null;
          })}
          <Box style={{ flex: 1 }} />
          {!asked ? (
            <Button leftSection={<IconEye size={16} stroke={1.6} />} onClick={() => setAsked(true)} disabled={missing}>
              Show report
            </Button>
          ) : null}
          <Button
            variant="default"
            leftSection={<IconDownload size={16} stroke={1.6} />}
            disabled={missing}
            onClick={() => catalog.tableCsv(spec.path, vals, `${spec.file}.csv`).catch((e) => toast.err(e, 'Export failed'))}
          >
            Export CSV
          </Button>
        </Group>
        {missing ? (
          <Text size="sm" c="dimmed">
            Pick an employee to see their punches.
          </Text>
        ) : !asked ? (
          <Text size="sm" c="dimmed">
            Choose the filters, then show the report on screen or export it.
          </Text>
        ) : null}
        {data && ready ? (
          <Group gap="xs">
            <Badge variant="light" color="gray">
              {total.toLocaleString('en-US')} {total === 1 ? 'row' : 'rows'}
            </Badge>
            {total > SCREEN_ROWS ? (
              <Text size="xs" c="dimmed">
                Showing the first {SCREEN_ROWS.toLocaleString('en-US')} on screen; the CSV has all of them.
              </Text>
            ) : null}
            <Box style={{ flex: 1 }} />
            <TextInput
              size="xs"
              w={220}
              placeholder="Find a person"
              aria-label="Find a person by code or name"
              leftSection={<IconSearch size={14} stroke={1.6} />}
              value={needle}
              onChange={(e) => setNeedle(e.currentTarget.value)}
            />
          </Group>
        ) : null}
        {spec.checks && checks.length ? (
          <Group gap="sm" align="flex-end" wrap="wrap">
            <MultiSelect
              label={spec.checks === 'documents' ? 'Documents' : 'Checks'}
              data={checks.map((c) => ({ value: c.key, label: c.label }))}
              value={shownChecks}
              onChange={setShown}
              searchable
              w={{ base: '100%', sm: 520 }}
            />
            {spec.checks === 'records' ? (
              <Select
                label="Missing"
                placeholder="Anything"
                data={checks.map((c) => ({ value: c.id, label: c.label }))}
                value={vals.missing ?? null}
                onChange={(v) => set('missing', v)}
                clearable
                searchable
                w={210}
              />
            ) : null}
          </Group>
        ) : null}
        {ready ? (
          <ReportTable
            columns={columns}
            rows={rows}
            loading={loading && !data}
            {...(spec.checks
              ? {
                  selection: {
                    selected: picked,
                    onSelect: setPicked,
                    bulkBar: (
                      <Button
                        size="xs"
                        leftSection={<IconSend size={14} stroke={1.8} />}
                        loading={reminding}
                        onClick={() => void remindTo([...picked])}
                      >
                        Send reminder
                      </Button>
                    ),
                  },
                  rowAction: (r) => (
                    <Button size="compact-xs" variant="default" disabled={reminding} onClick={() => void remindTo([r.employee_id])}>
                      Remind
                    </Button>
                  ),
                }
              : {})}
          />
        ) : null}
      </Stack>
    </Modal>
  );
}
