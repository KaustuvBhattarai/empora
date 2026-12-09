/**
 * The information architecture of the signed-in app, in one place. The sidebar, the hubs (which page a URL shows and
 * which sibling pages it offers), the route guards in App.jsx, the command palette, the breadcrumbs, the browser
 * title, the landing page per role and the company switcher (lib/group canOpen) all read from here, so a link is
 * shown exactly when its page opens. Pure data and functions (no React); unit-tested in navigation.test.js.
 *
 * Shape: SECTIONS (sidebar headings) → modules (sidebar items, collapsible) → pages (one URL each). A page's URL does
 * not decide where it sits in the menu: pages keep their addresses while the menu groups them by the work people do.
 *
 * Access rules (every field optional; all present fields must pass):
 *   roles     one of these roles (admin passes every role check, as useAuth().hasRole does)
 *   employee  the account is linked to an employee record (the self-service pages)
 *   features  at least one of these modules is switched on (Settings → Features)
 *   group     what GET /me/companies allows: 'hub' | 'view' | 'admin' | 'companies' | 'transfer'
 *   orgChart  the org chart setting (Settings → Directory → Org chart) lets this person open the whole chart
 * A page opens when the route guard of its address (ROUTE_GUARDS) and its own rule both pass.
 *
 * Adding a page: add its route in App.jsx (or its element in pages/hubs.jsx) and one entry below.
 */
import { AREA, STAFF_ROLES } from './access';

// ---------------------------------------------------------------- route guards (App.jsx)

const EMPLOYEE = { employee: true };
const ATTENDANCE_TEAM = { roles: ['manager', ...AREA.attendance] };
const ATTENDANCE_ADMIN = { roles: AREA.attendance };
const MANAGER_OR_HR = { roles: ['manager', 'hr'] };
// My team (CH-16): managers and heads (a head holds the manager role) with an employee record, and named proxies (CH-15).
const TEAM = { team: true };
const HIRING_TEAM = { roles: ['manager', ...AREA.hiring] };
const INSIGHTS = { roles: AREA.insights };
const HR = { roles: ['hr'] };
const PAYROLL = { roles: AREA.payroll };
const CONTRACTORS = { roles: AREA.contractors, features: ['contractors'] };

/**
 * The guard App.jsx puts on each address. `exact` entries match only that path; the others match the path and
 * everything below it. The most specific match wins; an address with no entry is open to everyone signed in.
 */
export const ROUTE_GUARDS = [
  { path: '/me/attendance', rule: EMPLOYEE },
  { path: '/me/timesheet', rule: EMPLOYEE },
  { path: '/me/claims', rule: EMPLOYEE },
  { path: '/me/growth', rule: EMPLOYEE },
  { path: '/me/leave', rule: EMPLOYEE, exact: true },
  { path: '/me/payslips', rule: EMPLOYEE, exact: true },
  { path: '/me/payslips/tax', rule: EMPLOYEE, exact: true },
  { path: '/me/team', rule: TEAM, exact: true },
  { path: '/me/payslips/advance', rule: EMPLOYEE, exact: true },
  { path: '/me/payslips/allowances', rule: EMPLOYEE, exact: true },
  { path: '/me/help', rule: { features: ['helpdesk'] } },
  // Grievances are a statutory channel, not a help desk add-on (SEC-C-06): open to every employee whatever the Help desk
  // switch says.
  { path: '/me/help/grievances', rule: EMPLOYEE, exact: true },
  // Resigning belongs to the exits module (lifecycle), not the help desk (audit 04 §13 B8).
  { path: '/me/help/leaving', rule: { employee: true, features: ['lifecycle'] }, exact: true },
  { path: '/tasks', rule: { features: ['tasks'] } },
  { path: '/group', rule: { group: 'hub' } },
  { path: '/attendance', rule: ATTENDANCE_TEAM },
  { path: '/leave', rule: ATTENDANCE_TEAM },
  { path: '/expenses', rule: MANAGER_OR_HR },
  { path: '/performance', rule: MANAGER_OR_HR },
  { path: '/hiring', rule: HIRING_TEAM },
  { path: '/overview', rule: INSIGHTS, exact: true },
  { path: '/insights', rule: INSIGHTS, exact: true },
  { path: '/employees', rule: HR },
  { path: '/helpdesk', rule: { ...HR, features: ['helpdesk'] }, exact: true },
  { path: '/relations', rule: HR },
  { path: '/reports', rule: HR },
  // The report builder also serves payroll admins, who may run Pay master (docs/rigo-parity RP-1).
  { path: '/reports/builder', rule: PAYROLL, exact: true },
  { path: '/settings', rule: HR },
  { path: '/payroll', rule: PAYROLL },
  { path: '/contractors', rule: CONTRACTORS },
  // Screens of the HR menu that Empora does not have yet (lib/rigoNav): each also follows its module's rule.
  { path: '/planned', rule: { roles: STAFF_ROLES } },
];

/** The rule of App.jsx's guard for an address (query string ignored); `{}` when the address is open to everyone. */
export function guardFor(path) {
  const p = stripPath(path);
  let best = null;
  for (const g of ROUTE_GUARDS) {
    const hit = g.exact ? p === g.path : p === g.path || p.startsWith(`${g.path}/`);
    if (hit && (!best || g.path.length > best.path.length)) best = g;
  }
  return best ? best.rule : {};
}

// ---------------------------------------------------------------- the menu

/**
 * `label`: the short name in the menu. `title`: the page heading and browser title when it differs from the label.
 * `description`: one line saying what the page is for (palette, and the page header when the page has none).
 * `keywords`: other words people search with. `badge: 'approvals'`: show the count of requests waiting.
 */
export const SECTIONS = [
  {
    id: 'start',
    modules: [
      {
        id: 'home',
        label: 'Home',
        icon: 'home',
        pages: [
          {
            path: '/',
            label: 'Home',
            description: 'Clock in and out, see your day, and what needs your attention.',
            rule: EMPLOYEE,
            keywords: ['today', 'clock in', 'clock out', 'punch', 'dashboard'],
          },
        ],
      },
      {
        id: 'overview',
        label: 'Overview',
        icon: 'overview',
        pages: [
          {
            path: '/overview',
            label: 'Overview',
            title: 'Company overview',
            description: 'Who is in today, requests waiting and anything that needs attention.',
            keywords: ['dashboard', 'today', 'home'],
          },
        ],
      },
      {
        id: 'approvals',
        label: 'Approvals',
        icon: 'approvals',
        badge: 'approvals',
        pages: [
          {
            path: '/approvals',
            label: 'Approvals',
            description: 'Requests waiting for your decision: leave, corrections, overtime, claims and more.',
            keywords: ['approve', 'reject', 'requests', 'inbox', 'pending'],
          },
        ],
      },
      {
        id: 'group',
        label: 'Group',
        icon: 'group',
        pages: [
          {
            path: '/group',
            label: 'Group overview',
            description: 'Every company of the group at a glance.',
            rule: { group: 'view' },
            keywords: ['companies', 'consolidated', 'all companies', 'group dashboard', 'sister company'],
          },
          {
            path: '/group/people',
            label: 'Group people',
            description: 'Everyone who works in the companies of the group.',
            rule: { group: 'view' },
            keywords: ['headcount', 'all companies', 'directory'],
          },
          {
            path: '/group/reports',
            label: 'Group reports',
            description: 'Reports across the companies of the group.',
            rule: { group: 'view' },
            keywords: ['consolidated', 'csv', 'export'],
          },
          {
            path: '/group/companies',
            label: 'Companies',
            title: 'Group companies',
            description: 'Add companies to the group and keep their details up to date.',
            rule: { group: 'companies' },
            keywords: ['add company', 'sister company', 'logo'],
          },
          {
            path: '/group/access',
            label: 'Access',
            title: 'Group access',
            description: 'Who works in which company, and their group roles.',
            rule: { group: 'admin' },
            keywords: ['membership', 'invite', 'group roles'],
          },
          {
            path: '/group/transfers',
            label: 'Transfers',
            title: 'Transfer to a sister company',
            description: 'Move an employee to another company of the group.',
            rule: { group: 'transfer' },
            keywords: ['move employee', 'transfer'],
          },
          {
            path: '/group/policies',
            label: 'Copy policies',
            description: 'Copy leave types and other policies from one company to another.',
            rule: { group: 'admin' },
            keywords: ['templates', 'leave types', 'policies'],
          },
        ],
      },
    ],
  },
  {
    id: 'me',
    label: 'My work',
    modules: [
      {
        id: 'my-team',
        label: 'My team',
        icon: 'myTeam',
        pages: [
          {
            path: '/me/team',
            label: 'My team',
            description: 'The people you manage, how they are today, and leave, time and overtime requests you file for them.',
            rule: TEAM,
            keywords: ['team', 'my team', 'subordinates', 'direct reports', 'my branch', 'my department', 'assign request', 'request for'],
          },
        ],
      },
      {
        id: 'my-attendance',
        label: 'My attendance',
        icon: 'myAttendance',
        pages: [
          {
            path: '/me/attendance',
            label: 'Attendance',
            title: 'My attendance',
            description: 'Your days, clock-ins and corrections, month by month.',
            keywords: ['my days', 'clock in', 'correction', 'regularisation', 'missed punch'],
          },
          {
            path: '/me/attendance/roster',
            label: 'My roster',
            description: 'Your shifts, and requests to swap a shift.',
            keywords: ['shift', 'shift swap', 'schedule'],
          },
          {
            path: '/me/attendance/holidays',
            label: 'Optional holidays',
            description: 'Choose the optional holidays you observe: each is a day off only for the people who take it.',
            keywords: ['optional holiday', 'festival', 'jitiya', 'lhosar', 'eid', 'observance'],
          },
          {
            path: '/me/attendance/overtime',
            label: 'My overtime',
            description: 'Ask for overtime, follow the decision and see what was recorded from your punches.',
            keywords: ['ot', 'overtime request', 'pre-approval', 'extra hours'],
          },
          {
            path: '/me/attendance/visits',
            label: 'Visits & breaks',
            description: 'Your field visits and breaks.',
            rule: { features: ['field'] },
            keywords: ['field visit', 'break'],
          },
          {
            path: '/me/attendance/kiosk',
            label: 'Kiosk badge',
            description: 'The badge you show at a clock-in kiosk.',
            rule: { features: ['field'] },
            keywords: ['qr', 'badge', 'kiosk'],
          },
          {
            path: '/me/attendance/devices',
            label: 'Clock-in devices',
            description: 'The phones you may clock in from.',
            keywords: ['phone', 'device'],
          },
        ],
      },
      {
        id: 'time-off',
        label: 'Time off',
        icon: 'timeOff',
        pages: [
          {
            path: '/me/leave',
            label: 'Time off',
            description: 'Request leave and see how many days you have left.',
            keywords: ['leave', 'holiday', 'vacation', 'apply leave', 'request time off', 'balance'],
          },
        ],
      },
      {
        id: 'timesheet',
        label: 'Timesheet',
        icon: 'timesheet',
        pages: [
          {
            path: '/me/timesheet',
            label: 'Timesheet',
            description: 'Log the time you spend on projects.',
            rule: { features: ['time'] },
            keywords: ['timer', 'project', 'hours', 'log time'],
          },
        ],
      },
      {
        id: 'my-pay',
        label: 'Payslips',
        icon: 'payslips',
        pages: [
          {
            path: '/me/payslips',
            label: 'Payslips',
            description: 'Your payslips and what you earned this year.',
            keywords: ['salary', 'pay', 'payslip', 'income'],
          },
          {
            path: '/me/payslips/tax',
            label: 'Tax savings',
            description: 'Your income tax for the year, and declarations that lower it.',
            keywords: ['tax', 'cit', 'insurance', 'declaration', 'tds'],
          },
          {
            path: '/me/payslips/advance',
            label: 'Salary advance',
            description: 'Request an advance on your salary, repaid from your pay.',
            keywords: ['advance', 'salary advance', 'loan', 'request an advance'],
          },
          {
            path: '/me/payslips/allowances',
            label: 'Allowances',
            description: 'Ask for an allowance your company offers, and follow the decision and payment.',
            keywords: ['allowance', 'allowance request'],
          },
        ],
      },
      {
        id: 'my-claims',
        label: 'Claims & travel',
        icon: 'claims',
        pages: [
          {
            path: '/me/claims',
            label: 'Expense claims',
            description: 'Claim back money you spent for work.',
            rule: { features: ['expenses'] },
            keywords: ['expense', 'reimbursement', 'bill', 'receipt'],
          },
          {
            path: '/me/claims/travel',
            label: 'Travel',
            description: 'Request a work trip and an advance, then settle it.',
            rule: { features: ['expenses'] },
            keywords: ['trip', 'tada', 'advance', 'travel'],
          },
        ],
      },
      {
        id: 'growth',
        label: 'Growth',
        icon: 'growth',
        pages: [
          {
            path: '/me/growth',
            label: 'Goals',
            title: 'My goals',
            description: 'Your goals and how far along they are.',
            rule: { features: ['performance'] },
            keywords: ['goals', 'kpi', 'okr'],
          },
          {
            path: '/me/growth/reviews',
            label: 'Reviews',
            title: 'My reviews',
            description: 'Your performance reviews.',
            rule: { features: ['performance'] },
            keywords: ['appraisal', 'review', 'self review'],
          },
          {
            path: '/me/growth/one-on-ones',
            label: '1-on-1s',
            description: 'Notes and agreed actions from your one-on-one meetings.',
            rule: { features: ['performance'] },
            keywords: ['one on one', 'meeting', '1:1'],
          },
          {
            path: '/me/growth/feedback',
            label: 'Feedback',
            description: 'Feedback you gave and received.',
            rule: { features: ['performance'] },
            keywords: ['praise', 'feedback'],
          },
          {
            path: '/me/growth/learning',
            label: 'Learning',
            title: 'My learning',
            description: 'Your courses, training and certificates.',
            rule: { features: ['learning'] },
            keywords: ['training', 'course', 'certificate'],
          },
        ],
      },
      {
        // Every document in one place: the person's own, the company's shared ones, and signing (received and sent).
        // The pages keep their addresses (links in e-mails, onboarding tasks and tours point at them).
        id: 'documents',
        label: 'Documents',
        icon: 'documents',
        pages: [
          {
            path: '/me/profile/documents',
            label: 'My documents',
            description: 'Your documents, and letters you can ask HR for.',
            rule: { employee: true, features: ['documents'] },
            keywords: ['documents', 'letters', 'experience letter', 'salary certificate', 'personal documents'],
          },
          {
            path: '/me/profile/documents/shared',
            label: 'Company documents',
            description: 'Policies and documents the company shares with you, to read and acknowledge.',
            rule: { employee: true, features: ['documents'] },
            keywords: ['policies', 'policy', 'handbook', 'shared documents', 'company documents', 'acknowledge'],
          },
          {
            // Everyone who signs, and HR who sends: folders of documents to sign, waiting on others, drafts and done.
            // HR opens it without an employee record (for what the company sent); others sign as employees.
            path: '/me/profile/sign',
            label: 'Signing',
            title: 'Signing',
            description: 'Documents to sign, and documents sent for signing: who has signed, and the signed copies.',
            rule: { features: ['documents'], anyOf: [{ employee: true }, { roles: ['hr'] }] },
            keywords: [
              'sign',
              'e-sign',
              'esign',
              'signature',
              'contract',
              'agreement',
              'signed copy',
              'signed pdf',
              'received',
              'sent',
              'send for signing',
              'to sign',
              'action required',
            ],
          },
          {
            path: '/me/profile/signature',
            label: 'My signature',
            description: 'The signature you sign documents with: draw it, type it or upload a photo.',
            rule: { employee: true },
            keywords: ['signature', 'my signature', 'e-sign', 'initials'],
          },
        ],
      },
      {
        id: 'tasks',
        label: 'Tasks',
        icon: 'tasks',
        pages: [
          {
            path: '/tasks',
            label: 'Tasks',
            description: 'Task boards for you and your team.',
            keywords: ['to-do', 'todo', 'board', 'kanban', 'checklist'],
          },
        ],
      },
      {
        id: 'ask-hr',
        label: 'Ask HR',
        icon: 'askHr',
        pages: [
          {
            path: '/me/help',
            label: 'Questions',
            title: 'Ask HR',
            description: 'Ask HR a question and follow the answer.',
            keywords: ['help desk', 'ticket', 'question', 'hr help', 'resign', 'support'],
          },
          {
            path: '/me/help/grievances',
            label: 'Grievances',
            title: 'My grievances',
            description: 'Raise a grievance, confidentially if you need to.',
            keywords: ['grievance', 'complaint', 'raise a grievance', 'harassment'],
          },
          {
            path: '/me/help/leaving',
            label: 'Leaving',
            title: 'Leaving the company',
            description: 'Resign, follow your notice and clearance, and see the company assets you hold.',
            keywords: ['resign', 'resignation', 'notice period', 'last working day', 'exit interview', 'clearance'],
          },
        ],
      },
    ],
  },
  {
    id: 'company',
    label: 'Company',
    modules: [
      {
        id: 'directory',
        label: 'Directory',
        icon: 'directory',
        pages: [
          {
            path: '/people',
            label: 'People',
            title: 'People directory',
            description: 'Find colleagues and how to reach them.',
            keywords: ['directory', 'colleagues', 'phone', 'contact', 'people'],
          },
          {
            path: '/people/org-chart',
            label: 'Org chart',
            description: 'Who reports to whom.',
            keywords: ['organisation chart', 'reporting line', 'hierarchy'],
            // HR may keep the chart to managers and HR, or to HR alone (people.orgChart).
            rule: { orgChart: true },
          },
        ],
      },
      {
        id: 'engage',
        label: 'Engage',
        icon: 'engage',
        pages: [
          {
            path: '/engage',
            label: 'Feed',
            title: 'Company feed',
            description: 'Announcements, kudos, birthdays and work anniversaries.',
            keywords: ['kudos', 'announcements', 'birthdays', 'news'],
          },
          {
            path: '/engage/notices',
            label: 'Notices',
            description: 'Draft, publish and unpublish notices for everyone or chosen people.',
            rule: { roles: ['hr'] },
            keywords: ['notice', 'announcement', 'circular', 'publish'],
          },
          {
            path: '/engage/surveys',
            label: 'Surveys & polls',
            description: 'Answer company surveys and polls.',
            rule: { features: ['surveys'] },
            keywords: ['survey', 'poll', 'enps'],
          },
          {
            path: '/engage/pulse',
            label: 'Pulse',
            description: 'Engagement index, favourable score, satisfaction and red flags from the weekly pulse.',
            rule: { roles: ['hr'], features: ['surveys'] },
            keywords: ['pulse', 'engagement index', 'red flags', 'burnout', 'turnover risk'],
          },
          {
            path: '/engage/recognition',
            label: 'Recognition',
            description: 'Top rank of appreciations by value and period, and kudos waiting for review.',
            rule: { roles: ['hr'], features: ['kudos'] },
            keywords: ['vibes', 'appreciation', 'kudos', 'leaderboard', 'top rank'],
          },
          {
            path: '/engage/suggestions',
            label: 'Suggestions',
            description: 'Ideas and suggestions from employees.',
            rule: { roles: ['hr'], features: ['suggestions'] },
            keywords: ['ideas', 'suggestion box'],
          },
        ],
      },
    ],
  },
  {
    id: 'people',
    label: 'People',
    modules: [
      {
        id: 'employees',
        label: 'Employees',
        icon: 'employees',
        pages: [
          {
            path: '/employees',
            label: 'All employees',
            title: 'Employees',
            description: 'Every employee record: add, import and update people.',
            keywords: ['staff', 'add employee', 'import', 'records', 'hire'],
          },
          {
            path: '/employees/onboarding',
            label: 'Onboarding',
            description: 'New joiners and their joining checklists.',
            rule: { features: ['lifecycle'] },
            keywords: ['joining', 'new joiner', 'checklist', 'probation'],
          },
          {
            path: '/employees/exits',
            label: 'Exits',
            description: 'Resignations, notice periods, clearance and final settlement.',
            rule: { features: ['lifecycle'] },
            keywords: ['resignation', 'exit', 'offboarding', 'clearance', 'final settlement'],
          },
          {
            path: '/employees/documents',
            label: 'Documents & letters',
            description: 'Employee documents to verify, and letter requests.',
            rule: { features: ['documents'] },
            keywords: ['documents', 'letters', 'certificate', 'experience letter', 'verify'],
          },
          {
            path: '/employees/events',
            label: 'Events',
            title: 'Employee events',
            description: 'Promotions, transfers and other career events of every employee, and those waiting for approval.',
            rule: { roles: ['hr'] },
            keywords: ['employee events', 'promotion', 'transfer', 'career', 'event register'],
          },
          {
            path: '/employees/requests',
            label: 'Change requests',
            title: 'Profile change requests',
            description: 'Changes employees asked for in their own records.',
            keywords: ['profile change', 'update request', 'bank change'],
          },
          {
            path: '/employees/structure',
            label: 'Org structure',
            description: 'Departments, designations and branches.',
            keywords: ['departments', 'designations', 'branches', 'units', 'production line', 'section', 'cell'],
          },
          {
            path: '/employees/reporting',
            label: 'Managers and reporting',
            description: 'Who reports to whom, and manager changes for many people at once.',
            keywords: ['reporting line', 'supervisor', 'line manager', 'change manager', 'subordinates', 'direct reports'],
          },
          {
            path: '/employees/heads',
            label: 'Heads',
            title: 'Branch managers and department heads',
            description: 'Regular and acting heads, appointed and ended through approval.',
            rule: { roles: ['hr'] },
            keywords: ['assignment', 'branch manager', 'department head', 'acting head', 'head appointment'],
          },
          {
            path: '/employees/workforce',
            label: 'Workforce setup',
            description: 'Cost centres, worker categories and labour suppliers for plants and lines.',
            keywords: ['cost centre', 'worker category', 'contractor', 'labour supplier', 'plant', 'industrial'],
          },
          {
            path: '/relations/kye',
            label: 'Know your employee',
            description: 'Ask employees to review and confirm their records.',
            keywords: ['kye', 'verification', 'confirm records'],
          },
        ],
      },
      {
        id: 'relations',
        label: 'Employee relations',
        icon: 'relations',
        pages: [
          {
            path: '/relations',
            label: 'Grievances',
            description: 'Grievances raised by employees, and their handling.',
            keywords: ['grievance', 'complaint', 'case'],
          },
          {
            path: '/relations/disciplinary',
            label: 'Disciplinary',
            title: 'Disciplinary cases',
            description: 'Warnings, hearings and their outcomes.',
            keywords: ['warning', 'disciplinary', 'misconduct', 'hearing'],
          },
          {
            path: '/relations/milestones',
            label: 'Milestones',
            description: 'Service anniversaries, contracts ending and retirements coming up.',
            keywords: ['retirement', 'contract end', 'anniversary', 'probation end'],
          },
          {
            path: '/relations/assignments',
            label: 'Acting & deputation',
            description: 'People acting in another role or deputed elsewhere for a while.',
            keywords: ['acting', 'deputation', 'temporary assignment'],
          },
        ],
      },
      {
        id: 'helpdesk',
        label: 'Help desk',
        icon: 'helpdesk',
        pages: [
          {
            path: '/helpdesk',
            label: 'Help desk',
            description: 'Questions employees asked HR, and their answers.',
            keywords: ['tickets', 'queries', 'support', 'sla'],
          },
        ],
      },
    ],
  },
  {
    id: 'time',
    label: 'Time & attendance',
    modules: [
      {
        id: 'attendance',
        label: 'Attendance',
        icon: 'attendance',
        pages: [
          {
            path: '/attendance',
            label: 'Today',
            title: "Who's in today",
            description: 'Who has clocked in, who is late and who is away.',
            keywords: ["who's in", 'today', 'present', 'absent', 'late', 'team'],
          },
          {
            path: '/attendance/dashboard',
            label: 'Dashboard',
            title: 'Leave & time dashboard',
            description: 'At work, on leave, absent, on travel and on holiday for today, yesterday or the day before.',
            rule: ATTENDANCE_ADMIN,
            keywords: ['leave and time dashboard', 'on travel', 'on holiday', 'whereabout', 'where is', 'last synced'],
          },
          {
            path: '/attendance/summary',
            label: 'Summary',
            title: 'Attendance summary',
            description: "Each person's days as codes or in and out times, head-count by day, and the period's totals.",
            rule: MANAGER_OR_HR,
            keywords: ['attendance summary', 'periodic summary', 'day codes', 'time record', 'short', 'excess', 'head-count'],
          },
          {
            path: '/attendance/from-home',
            label: 'Work from home',
            description: 'Clock-ins made from home, with photo and location.',
            keywords: ['wfh', 'remote', 'from home'],
          },
          {
            path: '/attendance/visits',
            label: 'Field visits',
            description: 'People working in the field: visits and breaks.',
            rule: { features: ['field'] },
            keywords: ['field', 'visit', 'sales', 'break'],
          },
          {
            path: '/attendance/exceptions',
            label: 'Exceptions',
            title: 'Attendance exceptions',
            description: 'Days with a missing punch, an absence or overtime that payroll has not locked.',
            rule: ATTENDANCE_ADMIN,
            keywords: ['missing punch', 'exception', 'recalculate'],
          },
          {
            path: '/attendance/overnight',
            label: 'Night shifts',
            title: 'Overnight attendance check',
            description: 'Punches of the day before, the day and the day after; move a punch to the right day.',
            rule: ATTENDANCE_ADMIN,
            keywords: ['overnight', 'night shift', 'overnight attendance check', 'move punch', 'previous day check-out'],
          },
          {
            path: '/attendance/check',
            label: 'Attendance check',
            title: 'Employee attendance check',
            description: "One employee's days for a month, with the counts and a fix on each day.",
            rule: ATTENDANCE_ADMIN,
            keywords: ['employee attendance check', 'attendance of one employee', 'absent days', 'time issue'],
          },
          {
            path: '/attendance/time-requests',
            label: 'Time requests',
            description: 'Time requests and other attendance corrections by approval stage, with the device record; assign time.',
            rule: ATTENDANCE_ADMIN,
            keywords: ['correction requests', 'missed punch', 'regularisation', 'time request', 'assign time', 'initiated by'],
          },
          {
            path: '/attendance/issues',
            label: 'Issues and notifications',
            title: 'Attendance issues and notifications',
            description: 'Absent employees and pending time and leave approvals, with reminders to them and their managers.',
            keywords: ['issues', 'reminders', 'nudge', 'unexplained absence', 'notify all', 'pre-payroll attendance check'],
          },
          {
            path: '/attendance/fix',
            label: 'Assign time',
            description: "Set someone's missed check-in and check-out, on one or more days.",
            keywords: ['assign time', 'fix a punch', 'manual punch', 'correction', 'missed punch', 'regularise', 'time request'],
          },
          {
            path: '/attendance/quarantine',
            label: 'Punch review',
            title: 'Punches held for review',
            description:
              'Punches from terminals that were held back (future, very old or on a locked day) until someone accepts or rejects them.',
            rule: ATTENDANCE_ADMIN,
            keywords: ['quarantine', 'held punches', 'suspicious punches', 'terminal', 'gateway'],
          },
          {
            path: '/attendance/overtime',
            label: 'Overtime',
            description: 'Overtime pre-approvals and overtime worked, to approve, reject or turn into comp-off.',
            // Line managers decide their team's overtime too (the overtime API's reviewers).
            rule: ATTENDANCE_TEAM,
            keywords: ['ot', 'overtime slips', 'comp-off', 'ot register', 'pre-approval', 'overtime request'],
          },
        ],
      },
      {
        id: 'leave',
        label: 'Leave',
        icon: 'leave',
        pages: [
          {
            path: '/leave',
            label: 'Calendar',
            title: 'Leave calendar',
            description: 'Who is on leave, by day.',
            keywords: ['team calendar', 'who is away', 'time off'],
          },
          {
            path: '/leave/history',
            label: 'Leave requests',
            title: 'Leave requests',
            description: 'Every leave request, with its status, by tab, dates, employee, type, branch and department.',
            rule: ATTENDANCE_ADMIN,
            keywords: ['request history', 'leave requests'],
          },
          {
            path: '/leave/balances',
            label: 'Balances',
            title: 'Leave balances',
            description: "Everyone's leave balance, and adjustments: one employee, or closing balances as of a month end.",
            rule: ATTENDANCE_ADMIN,
            keywords: ['balance', 'adjust', 'credit', 'encash', 'month end', 'opening balance', 'import balances'],
          },
          {
            path: '/leave/current-balances',
            label: 'Current balances',
            title: 'Current leave balances',
            description: "Each employee's leave by type after booked leave, with the year summary and the leave log.",
            rule: ATTENDANCE_ADMIN,
            keywords: ['balance', 'leave balance', 'leave log', 'year summary'],
          },
          {
            path: '/leave/policies',
            label: 'Leave types',
            description: 'Leave types and their rules: entitlement, carry-forward and encashment.',
            rule: ATTENDANCE_ADMIN,
            keywords: ['policies', 'leave types', 'entitlement', 'sick leave', 'home leave'],
          },
          {
            path: '/leave/year-end',
            label: 'Year-end',
            title: 'Leave year-end',
            description: 'Close the leave year: what carries forward, what is paid out and what lapses, then apply it once.',
            rule: ATTENDANCE_ADMIN,
            keywords: ['carry forward', 'lapse', 'expiry', 'leave year', 'closing balances', 'encashment', 'pay out'],
          },
          {
            path: '/leave/sandwich-exceptions',
            label: 'Sandwich exceptions',
            title: 'Sandwich leave exceptions',
            description: 'Dates on which no day off is charged as leave, for everyone or one employee.',
            rule: ATTENDANCE_ADMIN,
            keywords: ['sandwich', 'clubbing', 'exception', 'day off'],
          },
        ],
      },
      {
        id: 'schedules',
        label: 'Rosters & timesheets',
        icon: 'rosters',
        pages: [
          {
            path: '/attendance/rosters',
            label: 'Rosters',
            title: 'Rosters & shift swaps',
            description: 'Plan who works which shift, and handle swap requests.',
            keywords: ['roster', 'schedule', 'shift swap', 'shift plan'],
          },
          {
            path: '/attendance/rotations',
            label: 'Rotations',
            description: 'Shift patterns and crews for continuous operations, applied to the roster.',
            rule: ATTENDANCE_ADMIN,
            keywords: ['rotation', 'crew', 'shift pattern', '3 shift', '4 crew', 'continuous'],
          },
          {
            path: '/attendance/timesheets',
            label: 'Timesheets',
            description: 'Time logged on projects, to review.',
            rule: { features: ['time'] },
            keywords: ['timesheet', 'hours', 'billable'],
          },
          {
            path: '/attendance/projects',
            label: 'Projects',
            description: 'Projects people log their time against.',
            rule: { ...ATTENDANCE_ADMIN, features: ['time'] },
            keywords: ['project', 'client', 'billing rate'],
          },
        ],
      },
      {
        id: 'attendance-setup',
        label: 'Attendance setup',
        icon: 'attendanceSetup',
        pages: [
          {
            path: '/settings/shifts',
            label: 'Shifts',
            description: 'Working hours, and the rules for late, half day and absent.',
            keywords: ['shift', 'working hours', 'grace', 'late rules'],
          },
          {
            path: '/settings/devices',
            label: 'Terminals',
            title: 'Attendance terminals',
            description: 'Fingerprint and face terminals, and which employee each PIN belongs to.',
            keywords: ['devices', 'biometric', 'zkteco', 'hikvision', 'fingerprint', 'map pin'],
          },
          {
            path: '/relations/devices',
            label: 'Clock-in phones',
            description: 'Approve the phones each employee may clock in from.',
            keywords: ['clock-in devices', 'phone', 'mobile', 'registered devices'],
          },
          {
            path: '/attendance/kiosks',
            label: 'Kiosks',
            description: 'Shared tablets where people clock in with their badge.',
            rule: { ...ATTENDANCE_ADMIN, features: ['field'] },
            keywords: ['kiosk', 'tablet', 'badge'],
          },
          {
            path: '/settings/locations',
            label: 'Locations',
            description: 'Places people may clock in from, and their radius.',
            keywords: ['geofence', 'location', 'site', 'office'],
          },
          {
            path: '/attendance/remote',
            label: 'Remote and flexi',
            description: 'Remote and hybrid categories, who is in them, work-from-home requests and the flexi settlement.',
            rule: ATTENDANCE_ADMIN,
            keywords: ['remote work', 'hybrid', 'wfh limit', 'remote requests', 'flexi', 'flexi settlement'],
          },
          {
            path: '/attendance/rules',
            label: 'Attendance rules',
            title: 'Attendance permission and rules',
            description: "Each person's check-in channels, geofencing, grace and exemptions, and their terminal ID.",
            rule: ATTENDANCE_ADMIN,
            keywords: ['attendance rules', 'device id', 'skip penalty', 'web check in', 'mobile check in', 'geofencing', 'grace'],
          },
          {
            path: '/attendance/penalties',
            label: 'Late penalties',
            title: 'Late penalties and attendance rules',
            description: 'The late penalty policy, the monthly calculation and sending penalty days to payroll.',
            rule: ATTENDANCE_ADMIN,
            keywords: ['late penalty', 'deduction', 'attendance rules'],
          },
          {
            path: '/attendance/upload',
            label: 'Upload attendance',
            description: 'Add punches in bulk from a CSV file.',
            rule: ATTENDANCE_ADMIN,
            keywords: ['csv', 'import', 'bulk', 'upload'],
          },
        ],
      },
    ],
  },
  {
    id: 'pay',
    label: 'Pay & expenses',
    modules: [
      {
        id: 'payroll',
        label: 'Payroll',
        icon: 'payroll',
        pages: [
          {
            path: '/payroll/overview',
            label: 'Overview',
            title: 'Payroll overview',
            description: 'This period at a glance: the run, add-on pay, attendance, changes, alerts and waiting requests.',
            keywords: ['dashboard', 'payroll dashboard', 'current period', 'alerts', 'pending requests'],
          },
          {
            path: '/payroll',
            label: 'Pay runs',
            description: 'Calculate, check, approve and lock each month’s pay.',
            keywords: ['pay run', 'salary', 'run payroll', 'payslips', 'lock'],
          },
          {
            path: '/payroll/salary-attendance',
            label: 'Salary attendance',
            description: "Each person's days as a pay run pays them: day codes, loss of pay, the cut-off and re-opening.",
            keywords: ['salary attendance', 'lock attendance', 'cut-off', 'carried days', 're-open', 'loss of pay', 'lop'],
          },
          {
            path: '/payroll/assignments',
            label: 'Employee salaries',
            description: 'Who is paid on which salary structure, and how much.',
            keywords: ['salary', 'ctc', 'assignment', 'increment', 'revision'],
          },
          {
            path: '/payroll/pay-changes',
            label: 'Pay changes',
            description: 'Every change of pay by head, waiting, approved or rejected, with its posting month and arrears.',
            keywords: ['pay change', 'increment', 'revision', 'arrears', 'mass increment', 'cancellation'],
          },
          {
            path: '/payroll/import',
            label: 'Import salaries',
            description: 'Salary structures and pay heads for many people at once, from a sheet.',
            keywords: ['salary import', 'fixed income import', 'pay information', 'go-live', 'mass increment', 'bulk salary'],
          },
          {
            path: '/payroll/declarations',
            label: 'Tax declarations',
            description: 'Investment and insurance declarations that lower income tax.',
            keywords: ['tax', 'declaration', 'insurance', 'cit'],
          },
          {
            path: '/payroll/education-fees',
            label: 'Education fees',
            description: "Children's education fees for the tax deduction, and their summary.",
            keywords: ['education fee', 'school fee', 'children', 'tuition', 'tax'],
          },
          {
            path: '/payroll/project-pay',
            label: 'Project pay distribution',
            description: "Each person's pay shared between projects, and the pay by project.",
            keywords: ['project pay', 'project allocation', 'donor', 'project cost'],
          },
          {
            path: '/payroll/loans',
            label: 'Loans & advances',
            description: 'Salary advances and loans, their repayment schedules, and the balances brought over from Rigo.',
            keywords: ['loan', 'advance', 'emi', 'recovery', 'loan deduction', 'advance deduction', 'vehicle scheme'],
          },
          {
            path: '/payroll/held-pay',
            label: 'Held and stopped pay',
            description: 'Pay stopped for a leave of absence or a suspension until it resumes, and pay held back from a pay run.',
            keywords: ['hold', 'release', 'withheld', 'stop pay', 'stop payment', 'resume payment', 'suspension'],
          },
          {
            path: '/payroll/bank-transfers',
            label: 'Bank transfers',
            description: 'Bank transfer batches made from pay runs, and what the bank reported.',
            keywords: ['bank', 'transfer', 'batch', 'fund transfer history'],
          },
          {
            path: '/payroll/ssf-additional',
            label: 'Additional SSF',
            description: 'Voluntary SSF on top of the 11% of Basic, from a month.',
            keywords: ['ssf', 'additional ssf', 'voluntary', 'ssf request'],
          },
          {
            path: '/payroll/no-shift',
            label: 'Employees without a shift',
            description: 'Salaried people with working days no shift or roster covers, to fix before the pay run.',
            keywords: ['no shift', 'unscheduled', 'roster gaps', 'shift assignment', 'pre-flight'],
          },
          {
            path: '/payroll/optimum-cit',
            label: 'Optimum CIT',
            description: 'Who could save tax with a larger CIT contribution.',
            keywords: ['cit', 'citizen investment trust', 'tax saving'],
          },
          {
            path: '/payroll/cost-centres',
            label: 'Labour cost by cost centre',
            description: 'A pay run’s gross pay, overtime, allowances and employer contributions by cost centre.',
            keywords: ['cost centre', 'labour cost', 'plant', 'line', 'department cost'],
          },
          {
            path: '/payroll/reports',
            label: 'Payroll reports',
            description: 'Statutory and payroll reports: SSF, TDS, salary sheets and liabilities.',
            keywords: ['ssf', 'tds', 'salary sheet', 'statutory'],
          },
          {
            path: '/payroll/reports/journal',
            label: 'Salary journal',
            description: 'The accounting voucher of a month’s locked pay: each pay head on its account, debits and credits.',
            keywords: ['journal', 'voucher', 'accounting', 'ledger', 'gl', 'debit', 'credit'],
          },
        ],
      },
      {
        id: 'payroll-setup',
        label: 'Payroll setup',
        icon: 'payrollSetup',
        pages: [
          {
            path: '/payroll/structures',
            label: 'Salary structures',
            description: 'Pay components and the structures that bundle them.',
            keywords: ['components', 'structure', 'allowance', 'basic', 'formula'],
          },
          {
            path: '/payroll/festival',
            label: 'Festival allowance',
            description: 'How the Dashain or other festival allowance is worked out, with its estimate per person.',
            keywords: ['dashain', 'festival', 'bonus', 'estimate', 'tihar'],
          },
          {
            path: '/payroll/child-education',
            label: 'Children education allowance',
            description: 'An amount a month for each eligible child, paid with the salary.',
            keywords: ['children education allowance', 'child allowance', 'school allowance'],
          },
          {
            path: '/payroll/pay-matrix',
            label: 'Defined pay matrix',
            description: "A head's amount for each level and grade, in versions from a date.",
            keywords: ['pay matrix', 'pay scale', 'grade', 'level', 'salary scale'],
          },
          {
            path: '/payroll/allowances',
            label: 'Shift & night allowances',
            description: 'Your own rules for shift and night allowances, paid by pay runs.',
            keywords: ['shift allowance', 'night allowance', 'night shift', 'allowance rule'],
          },
          {
            path: '/payroll/opening-balances',
            label: 'Opening balances',
            description: 'Year-to-date figures carried over from the previous payroll system.',
            keywords: ['opening balance', 'migration', 'ytd'],
          },
          {
            path: '/payroll/rules',
            label: 'Tax & SSF rules',
            description: 'Income tax slabs, SSF and other statutory rates, by effective date.',
            keywords: ['tax slab', 'ssf', 'statutory rules', 'rates'],
          },
          {
            path: '/payroll/accounting',
            label: 'Voucher setting',
            description: 'Accounts of the salary voucher, the account of each pay head, and employee ledger codes.',
            keywords: ['voucher', 'account', 'ledger code', 'gl mapping', 'accounting', 'journal'],
          },
          {
            path: '/payroll/options',
            label: 'Payroll options',
            description: 'The salary advance rule, and pay heads to stop when an employee changes branch.',
            keywords: ['salary advance rule', 'advance', 'reset income', 'branch transfer', 'options'],
          },
        ],
      },
      {
        id: 'expenses',
        label: 'Expenses & travel',
        icon: 'expenses',
        pages: [
          {
            path: '/expenses',
            label: 'Claims',
            title: 'Expense claims',
            description: 'Expense claims to approve and to pay in the next pay run.',
            rule: { features: ['expenses'] },
            keywords: ['claims', 'reimbursement', 'expense'],
          },
          {
            path: '/expenses/travel',
            label: 'Travel',
            title: 'Travel requests',
            description: 'Work trips and travel advances to settle.',
            rule: { features: ['expenses'] },
            keywords: ['travel', 'tada', 'advance', 'trip'],
          },
          {
            path: '/expenses/policies',
            label: 'Expense policies',
            description: 'What can be claimed, and the limits.',
            rule: { roles: ['hr'], features: ['expenses'] },
            keywords: ['limits', 'policy', 'per diem'],
          },
        ],
      },
    ],
  },
  {
    id: 'contractors',
    label: 'Contractors',
    modules: [
      {
        id: 'contractor-payments',
        label: 'Contractor payments',
        icon: 'contractorPayments',
        pages: [
          {
            path: '/contractors',
            label: 'Overview',
            title: 'Contractor payments',
            description: 'What contractors are owed, what waits for approval and what was paid this month.',
            keywords: ['contractor', 'supplier', 'manpower', 'vendor', 'outstanding'],
          },
          {
            path: '/contractors/payments',
            label: 'Payments',
            description: 'Bills from labour suppliers and individual contractors, from draft to paid.',
            keywords: ['bill', 'invoice', 'contractor bill', 'supplier bill', 'vat', 'tds', 'bank list', 'wage sheet', 'attendance bill'],
          },
          {
            path: '/contractors/reports',
            label: 'Reports',
            title: 'Contractor reports',
            description: 'Ledger per contractor, the monthly TDS register and contractor cost by cost centre.',
            keywords: ['ledger', 'tds register', 'outstanding', 'cost centre', 'contractor cost'],
          },
        ],
      },
      {
        id: 'contractor-setup',
        label: 'Contractor setup',
        icon: 'contractorSetup',
        pages: [
          {
            path: '/contractors/directory',
            label: 'Contractors',
            title: 'Contractor directory',
            description: 'Labour suppliers and individual contractors, with their tax and bank details.',
            keywords: ['labour supplier', 'manpower company', 'freelancer', 'consultant', 'pan', 'vat'],
          },
          {
            path: '/contractors/rates',
            label: 'Agreed rates',
            description: 'Day, hour and job rates agreed with each contractor or contract worker.',
            keywords: ['rate', 'day rate', 'hourly rate', 'service charge', 'wage rate'],
          },
        ],
      },
    ],
  },
  {
    id: 'talent',
    label: 'Talent',
    modules: [
      {
        id: 'hiring',
        label: 'Hiring',
        icon: 'hiring',
        pages: [
          {
            path: '/hiring',
            label: 'Jobs',
            title: 'Jobs',
            description: 'Open roles, published to the careers page.',
            rule: { features: ['hiring'] },
            keywords: ['jobs', 'vacancy', 'recruitment', 'opening'],
          },
          {
            path: '/hiring/pipeline',
            label: 'Candidates',
            description: 'Every candidate, stage by stage.',
            rule: { features: ['hiring'] },
            keywords: ['candidates', 'pipeline', 'applicants', 'offer'],
          },
          {
            path: '/hiring/interviews',
            label: 'Interviews',
            description: 'Interviews scheduled, and their feedback.',
            rule: { features: ['hiring'] },
            keywords: ['interview', 'schedule', 'feedback'],
          },
          {
            path: '/hiring/requisitions',
            label: 'Requisitions',
            description: 'Requests to hire, waiting for approval.',
            rule: { features: ['hiring'] },
            keywords: ['requisition', 'headcount request', 'manpower'],
          },
        ],
      },
      {
        id: 'performance',
        label: 'Performance',
        icon: 'performance',
        pages: [
          {
            path: '/performance',
            label: 'Goals',
            title: 'Team goals',
            description: 'Goals of your team, and their progress.',
            rule: { features: ['performance'] },
            keywords: ['goals', 'kpi', 'okr'],
          },
          {
            path: '/performance/reviews',
            label: 'Review cycles',
            description: 'Performance review cycles and their progress.',
            rule: { features: ['performance'] },
            keywords: ['appraisal', 'review cycle', 'rating'],
          },
          {
            path: '/performance/learning',
            label: 'Learning',
            title: 'Learning & training',
            description: 'Courses, training sessions and certifications.',
            rule: { features: ['learning'] },
            keywords: ['training', 'course', 'certification', 'learning'],
          },
        ],
      },
    ],
  },
  {
    id: 'analytics',
    label: 'Reports & insights',
    modules: [
      {
        id: 'insights',
        label: 'Insights',
        icon: 'insights',
        pages: [
          {
            path: '/insights',
            label: 'Insights',
            title: 'Workforce insights',
            description: 'Headcount, joiners and leavers, attrition, people cost and attendance trends.',
            keywords: ['analytics', 'headcount', 'attrition', 'people cost', 'trends', 'charts'],
          },
        ],
      },
      {
        id: 'reports',
        label: 'Reports',
        icon: 'reports',
        pages: [
          {
            path: '/reports',
            label: 'Report catalogue',
            title: 'Reports',
            description: 'Ready-made reports to view or download.',
            keywords: ['export', 'csv', 'register', 'birthdays', 'nominees', 'headcount'],
          },
          {
            path: '/reports/builder',
            label: 'Build a report',
            description: 'Pick the columns and filters for your own report.',
            keywords: ['custom report', 'report builder'],
          },
          {
            path: '/reports/education',
            label: 'Education',
            description: 'Every qualification on file: level, degree, institution, country, major subjects and the year passed.',
            keywords: ['qualification', 'education', 'degree', 'major subjects'],
          },
          {
            path: '/reports/experience',
            label: 'Experience',
            description: 'Previous employment of each employee: organisation, designation, city, dates and responsibilities.',
            keywords: ['experience', 'previous employment', 'previous jobs'],
          },
          {
            path: '/reports/references',
            label: 'References',
            description: 'Referees each employee gave, with their organisation, position and contacts.',
            keywords: ['reference', 'referee', 'referrer'],
          },
        ],
      },
    ],
  },
  {
    id: 'admin',
    label: 'Administration',
    modules: [
      {
        id: 'settings',
        label: 'Settings',
        icon: 'settings',
        pages: [
          {
            path: '/settings',
            label: 'Company & rules',
            description: 'Company details, and the rules for attendance, leave, payroll and sign-in.',
            keywords: ['company', 'rules', 'policies', 'security', 'notifications'],
          },
          {
            path: '/settings/users',
            label: 'Users & roles',
            description: 'Who can sign in, and what each person may do.',
            keywords: ['users', 'roles', 'permissions', 'access', 'two-step reset', 'password reset', 'custom roles'],
          },
          {
            path: '/settings/change-log',
            label: 'Change log',
            description: 'Sign-ins, employee record changes and setting changes, with who made them and when.',
            keywords: ['audit log', 'history', 'change logs', 'activity', 'who changed'],
          },
          {
            path: '/settings/approvals',
            label: 'Approval flows',
            description: 'Who approves which request, step by step.',
            keywords: ['workflow', 'approvers', 'approval chain'],
          },
          {
            path: '/settings/holidays',
            label: 'Holidays',
            title: 'Public holidays',
            description: 'Public holidays, by year and by branch.',
            keywords: ['public holiday', 'calendar', 'dashain', 'tihar'],
          },
          {
            path: '/settings/features',
            label: 'Features',
            description: 'Switch modules on or off for this company.',
            keywords: ['modules', 'switch on', 'switch off'],
          },
          {
            path: '/settings/data-import',
            label: 'Data import',
            description: 'Employees, their account details and their pay from a spreadsheet: check every row, then import.',
            keywords: ['import', 'upload', 'excel', 'xlsx', 'csv', 'basic info', 'account and codes', 'bulk', 'migration'],
          },
          {
            path: '/settings/setup',
            label: 'Setup checklist',
            description: 'What is left to set up before going live.',
            keywords: ['setup', 'getting started', 'go live'],
          },
          {
            path: '/settings/system-access',
            label: 'System access',
            description: 'Company systems, their owners and roles, who holds which, and every access change.',
            keywords: ['systems', 'access', 'system owner', 'access request', 'access log', 'offboarding'],
          },
          {
            path: '/settings/privacy',
            label: 'Privacy & retention',
            title: 'Privacy and retention',
            description: 'What the retention schedule would delete, and HR sign-off per category.',
            keywords: ['retention', 'privacy', 'data protection', 'delete old records', 'gdpr', 'sign-off'],
          },
        ],
      },
    ],
  },
];

/** The account pages: reached from the account menu, not the sidebar. */
export const ACCOUNT = {
  id: 'account',
  label: 'Account',
  inSidebar: false,
  modules: [
    {
      id: 'profile',
      label: 'Profile',
      icon: 'profile',
      pages: [
        {
          path: '/me/profile',
          label: 'Profile',
          title: 'My profile',
          description: 'Your personal and job details.',
          keywords: ['my details', 'address', 'contact', 'bank'],
        },
        {
          path: '/me/profile/security',
          label: 'Sign-in security',
          description: 'Your password, two-step sign-in and where you are signed in.',
          keywords: ['password', 'two-step', '2fa', 'sessions', 'change password'],
        },
        {
          path: '/me/profile/appearance',
          label: 'Appearance',
          description: 'How Empora looks for you on this device: light, dark or pitch black, the accent colour and the background.',
          keywords: ['appearance', 'theme', 'dark mode', 'pitch black', 'black', 'background', 'wallpaper', 'accent', 'colour', 'color'],
        },
        {
          path: '/me/profile/conduct',
          label: 'Conduct',
          description: 'Notices and warnings addressed to you.',
          rule: { employee: true },
          keywords: ['warning', 'notice'],
        },
        {
          path: '/me/profile/privacy',
          label: 'Privacy & my data',
          description: 'The data Empora holds about you, and how to get a copy.',
          rule: { employee: true },
          keywords: ['privacy', 'my data', 'download my data'],
        },
      ],
    },
    {
      id: 'notifications',
      label: 'Notifications',
      icon: 'notifications',
      pages: [
        {
          path: '/me/notifications',
          label: 'Notifications',
          description: 'Everything Empora told you about.',
          keywords: ['alerts', 'inbox', 'messages'],
        },
      ],
    },
  ],
};

/** Pages for one record: never in a menu, but they have a place for breadcrumbs and the browser title. */
export const RECORD_PAGES = [
  { pattern: /^\/employees\/[^/]+$/, path: '/employees/:id', label: 'Employee record', parent: '/employees' },
  { pattern: /^\/payroll\/runs\/[^/]+$/, path: '/payroll/runs/:id', label: 'Pay run', parent: '/payroll' },
  { pattern: /^\/payroll\/runs\/[^/]+\/arrears$/, path: '/payroll/runs/:id/arrears', label: 'Arrear review', parent: '/payroll' },
  {
    pattern: /^\/payroll\/pay-changes\/mass\/[^/]+$/,
    path: '/payroll/pay-changes/mass/:id',
    label: 'Mass increment',
    parent: '/payroll/pay-changes',
  },
  { pattern: /^\/me\/payslips\/(?!tax$|advance$)[^/]+$/, path: '/me/payslips/:id', label: 'Payslip', parent: '/me/payslips' },
  { pattern: /^\/tasks\/[^/]+$/, path: '/tasks/:boardId', label: 'Task board', parent: '/tasks' },
  {
    pattern: /^\/contractors\/payments\/[^/]+$/,
    path: '/contractors/payments/:id',
    label: 'Contractor payment',
    parent: '/contractors/payments',
  },
];

export const ALL_SECTIONS = [...SECTIONS, ACCOUNT];

// ---------------------------------------------------------------- access

/**
 * The facts a rule is checked against. `user`: GET /auth/me's user; `featureOn(key)`: the company's module switches
 * (lib/features); `group`: lib/group groupAccess(GET /me/companies).
 */
export function accessContext(user, featureOn, group) {
  return {
    roles: user?.roles ?? [],
    employee: !!user?.employeeId,
    // A named proxy today (CH-15): files requests for someone through My team.
    actsFor: !!user?.actsFor,
    // Whether the org chart setting lets this person open the whole chart (GET /auth/me's user.orgChart). An account
    // loaded before the flag existed counts as allowed: the server still decides what the chart shows.
    orgChart: user?.orgChart !== false,
    featureOn: featureOn ?? (() => true),
    group: group ?? {},
  };
}

function hasAnyRole(roles, wanted) {
  // owner (the cross-company support account) and admin both pass every company role check, as the server's
  // auth.has_role does; owner is above admin.
  return roles.includes('owner') || roles.includes('admin') || wanted.some((r) => roles.includes(r));
}

function groupAllows(group, need) {
  if (need === 'companies') return !!(group.admin || group.startGroup);
  return !!group[need];
}

/** Whether a rule passes for this person. A missing rule passes. */
export function allows(rule, ctx) {
  if (!rule) return true;
  if (rule.roles && rule.roles.length && !hasAnyRole(ctx.roles, rule.roles)) return false;
  if (rule.employee && !ctx.employee) return false;
  if (rule.features && rule.features.length && !rule.features.some((f) => ctx.featureOn(f))) return false;
  if (rule.group && !groupAllows(ctx.group, rule.group)) return false;
  // My team: a manager or head, or a named proxy, with an employee record.
  if (rule.team && !(ctx.employee && (hasAnyRole(ctx.roles, ['manager']) || ctx.actsFor))) return false;
  if (rule.orgChart && !ctx.orgChart) return false;
  // Either of several rules (Signing: an employee who signs, or HR who sends).
  if (rule.anyOf && rule.anyOf.length && !rule.anyOf.some((r) => allows(r, ctx))) return false;
  return true;
}

function stripPath(path) {
  const p = String(path ?? '/').split(/[?#]/)[0] || '/';
  return p.length > 1 ? p.replace(/\/+$/, '') : p;
}

const PAGE_INDEX = new Map();
for (const section of ALL_SECTIONS)
  for (const module of section.modules) for (const page of module.pages) PAGE_INDEX.set(page.path, { page, module, section });

/** The menu entry of an address: `{ page, module, section }` (a record page gets its parent's module), or null. */
export function findPage(path) {
  const p = stripPath(path);
  const hit = PAGE_INDEX.get(p);
  if (hit) return hit;
  const record = RECORD_PAGES.find((r) => r.pattern.test(p));
  if (!record) return null;
  const parent = PAGE_INDEX.get(record.parent);
  return parent ? { page: record, module: parent.module, section: parent.section, parent: parent.page, record: true } : null;
}

/** Whether this person can open the page at an address: its route guard and its own rule both pass. */
export function canOpen(path, ctx) {
  if (!allows(guardFor(path), ctx)) return false;
  const hit = findPage(path);
  if (!hit) return true;
  if (hit.record) return allows(hit.parent.rule, ctx);
  return allows(hit.page.rule, ctx);
}

/** The pages of a module this person can open, in menu order. */
export function visiblePages(module, ctx) {
  return module.pages.filter((p) => canOpen(p.path, ctx));
}

/** The sidebar for this person: sections → modules → pages, with everything they cannot open left out. */
export function visibleNav(ctx, sections = SECTIONS) {
  return sections
    .map((s) => ({
      ...s,
      modules: s.modules.map((m) => ({ ...m, pages: visiblePages(m, ctx) })).filter((m) => m.pages.length > 0),
    }))
    .filter((s) => s.modules.length > 0);
}

/** The page's title: the heading and browser title. */
export function pageTitle(page) {
  return page?.title ?? page?.label ?? '';
}

/** The visible pages next to this address (its module's pages); empty when the address has no menu entry. */
export function siblingsOf(path, ctx) {
  const hit = findPage(path);
  return hit ? visiblePages(hit.module, ctx) : [];
}

/**
 * Breadcrumbs above a page's heading: the module (linking to its first page this person can open), then the parent
 * page of a record. Nothing for a page that is a module on its own.
 */
export function breadcrumbsFor(path, ctx) {
  const hit = findPage(path);
  if (!hit) return [];
  const pages = visiblePages(hit.module, ctx);
  const crumbs = [];
  if (hit.record) {
    const first = pages[0];
    if (hit.module.pages.length > 1 || hit.parent.path !== hit.module.pages[0].path) {
      if (first) crumbs.push({ label: hit.module.label, to: first.path });
      if (hit.parent.path !== first?.path && canOpen(hit.parent.path, ctx))
        crumbs.push({ label: pageTitle(hit.parent), to: hit.parent.path });
    } else if (canOpen(hit.parent.path, ctx)) crumbs.push({ label: pageTitle(hit.parent), to: hit.parent.path });
    return crumbs;
  }
  // "Attendance › Who's in today", but not "Employees › Employees": a crumb that repeats the heading says nothing.
  if (hit.module.pages.length > 1 && pages[0] && pageTitle(hit.page) !== hit.module.label)
    crumbs.push({ label: hit.module.label, to: pages[0].path });
  return crumbs;
}

// ---------------------------------------------------------------- landing page per role

/**
 * Where "/" takes someone (audit 03 NAV-4). People with an employee record start on their own day: clock-in, time
 * off and what waits for them. Without one, each role starts where its work is. A page is chosen only if this person
 * can open it, so nobody lands on an empty state or on "not available"; the people directory, open to everyone, is
 * the last resort.
 */
export const LANDING_ORDER = [
  { path: '/overview', roles: ['hr'] },
  { path: '/group', group: 'view' },
  { path: '/insights', roles: ['executive'] },
  { path: '/payroll', roles: ['payroll_admin'] },
  { path: '/attendance', roles: ['attendance_admin'] },
  { path: '/hiring', roles: ['recruiter'] },
  { path: '/approvals', roles: ['manager'] },
  { path: '/group/companies', group: 'companies' },
  { path: '/group/transfers', group: 'transfer' },
];

export const FALLBACK_LANDING = '/people';

export function landingPath(ctx) {
  if (ctx.employee) return '/';
  for (const l of LANDING_ORDER) {
    const wanted = l.roles ? hasAnyRole(ctx.roles, l.roles) : groupAllows(ctx.group, l.group);
    if (wanted && canOpen(l.path, ctx)) return l.path;
  }
  return FALLBACK_LANDING;
}

// ---------------------------------------------------------------- command palette

/**
 * Every page this person can open, for the command palette: the label, where it sits ("Attendance · Time &
 * attendance"), what it is for, and the words people search with.
 */
export function searchEntries(ctx) {
  const out = [];
  for (const section of ALL_SECTIONS)
    for (const module of section.modules)
      for (const page of visiblePages(module, ctx)) {
        const where = module.pages.length > 1 ? module.label : (section.label ?? '');
        out.push({
          id: page.path,
          path: page.path,
          label: pageTitle(page),
          group: section.label ?? 'Go to',
          where,
          description: page.description ?? '',
          icon: module.icon,
          keywords: [page.label, module.label, ...(page.keywords ?? [])],
        });
      }
  return out;
}

/** Whether the sidebar shows the approvals count on this module. */
export function showsApprovals(module) {
  return module.badge === 'approvals';
}

/** Roles with some management view (lib/access STAFF_ROLES), for callers that only need a yes/no. */
export function isStaff(ctx) {
  return hasAnyRole(ctx.roles, STAFF_ROLES);
}

/**
 * The command palette's search: every word typed must appear in the page's name, its other words or its description
 * ("add employee", "leave balance", "salary"). Pages whose name matches come first. Returns Spotlight groups
 * (`{ group, actions }`) in the order the groups first appear.
 */
export function paletteFilter(query, actions) {
  const words = String(query ?? '')
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean);
  const ranked = [];
  for (const a of actions) {
    const label = String(a.label ?? '').toLowerCase();
    const hay = [label, ...(a.keywords ?? []), a.description ?? ''].join(' ').toLowerCase();
    if (!words.every((w) => hay.includes(w))) continue;
    const q = words.join(' ');
    const rank = !q ? 0 : label.startsWith(q) ? 0 : label.includes(q) ? 1 : words.every((w) => label.includes(w)) ? 2 : 3;
    ranked.push({ a, rank });
  }
  ranked.sort((x, y) => x.rank - y.rank);
  const groups = [];
  const byName = new Map();
  for (const { a } of ranked) {
    const name = a.group ?? 'Go to';
    let g = byName.get(name);
    if (!g) {
      g = { group: name, actions: [] };
      byName.set(name, g);
      groups.push(g);
    }
    const { group: _group, ...rest } = a;
    g.actions.push(rest);
  }
  return groups;
}
