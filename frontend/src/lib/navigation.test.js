import { describe, expect, it } from 'vitest';
import { NAV_ICONS } from '../components/nav/navIcons';
import {
  ALL_SECTIONS,
  accessContext,
  allows,
  breadcrumbsFor,
  canOpen,
  findPage,
  guardFor,
  landingPath,
  pageTitle,
  paletteFilter,
  RECORD_PAGES,
  searchEntries,
  SECTIONS,
  siblingsOf,
  visibleNav,
} from './navigation';

const allOn = () => true;
const user = (roles, employeeId) => ({ id: 'u', roles, employeeId: employeeId ?? null });
const ctxFor = (roles, { employee = false, featureOn = allOn, group = {} } = {}) =>
  accessContext(user(roles, employee ? 'e1' : null), featureOn, group);

const ROLE = {
  employee: ctxFor(['employee'], { employee: true }),
  manager: ctxFor(['employee', 'manager'], { employee: true }),
  hr: ctxFor(['hr']),
  admin: ctxFor(['admin']),
  executive: ctxFor(['executive']),
  payroll: ctxFor(['payroll_admin']),
  attendance: ctxFor(['attendance_admin']),
  recruiter: ctxFor(['recruiter']),
  groupAdmin: ctxFor(['admin'], { group: { hub: true, view: true, admin: true, transfer: true } }),
  groupExecutive: ctxFor([], { group: { hub: true, view: true } }),
  nobody: ctxFor([]),
};

/** module id → visible page paths, for one person. */
function menu(ctx) {
  const out = {};
  for (const s of visibleNav(ctx)) for (const m of s.modules) out[m.id] = m.pages.map((p) => p.path);
  return out;
}

const allPages = ALL_SECTIONS.flatMap((s) => s.modules.flatMap((m) => m.pages));

describe('the menu definition', () => {
  it('lists every address once, with a label and a one-line description', () => {
    const paths = allPages.map((p) => p.path);
    expect(new Set(paths).size).toBe(paths.length);
    for (const p of allPages) {
      expect(p.label, p.path).toBeTruthy();
      expect(p.description, p.path).toMatch(/\.$/);
    }
  });
  it('gives every module an icon that exists', () => {
    for (const s of ALL_SECTIONS) for (const m of s.modules) expect(NAV_ICONS[m.icon], m.id).toBeTruthy();
  });
  it('keeps the old addresses (pages moved in the menu keep their URL)', () => {
    for (const path of ['/settings/shifts', '/settings/holidays', '/relations/kye', '/relations/devices', '/attendance/penalties'])
      expect(findPage(path)?.page.path).toBe(path);
  });
});

describe('guardFor (the route guards of App.jsx)', () => {
  it('matches a path and what is below it, never a longer word', () => {
    expect(guardFor('/attendance/exceptions').roles).toContain('attendance_admin');
    expect(guardFor('/employeesx')).toEqual({});
    expect(guardFor('/overview?x=1').roles).toEqual(['hr', 'executive']);
  });
  it('limits only the list pages of payslips to employees, not one payslip', () => {
    expect(guardFor('/me/payslips').employee).toBe(true);
    expect(guardFor('/me/payslips/tax').employee).toBe(true);
    expect(guardFor('/me/payslips/01934a2b')).toEqual({});
  });
  it('lets admin pass every role check, as useAuth().hasRole does', () => {
    expect(allows({ roles: ['payroll_admin'] }, ROLE.admin)).toBe(true);
    expect(allows({ roles: ['payroll_admin'] }, ROLE.hr)).toBe(false);
  });
  it('lets the owner (support) role pass every company role check, above admin', () => {
    const owner = ctxFor(['owner']);
    expect(allows({ roles: ['payroll_admin'] }, owner)).toBe(true);
    expect(allows({ roles: ['hr'] }, owner)).toBe(true);
    expect(allows({ roles: ['manager'] }, owner)).toBe(true);
    // Not an employee, so the self-service pages stay closed (there is no employee record behind them).
    expect(allows({ employee: true }, owner)).toBe(false);
  });
  it('lands the owner on a management page, not the self-service home', () => {
    expect(landingPath(ctxFor(['owner']))).toBe('/overview');
  });
});

describe('visibleNav per role', () => {
  it('shows an employee their own work and the company pages', () => {
    expect(Object.keys(menu(ROLE.employee))).toEqual([
      'home',
      'approvals',
      'my-attendance',
      'time-off',
      'timesheet',
      'my-pay',
      'my-claims',
      'growth',
      'documents',
      'tasks',
      'ask-hr',
      'directory',
      'engage',
    ]);
    expect(menu(ROLE.employee).engage).toEqual(['/engage', '/engage/surveys']);
    // Documents: their own, the company's shared ones and signing; sending for signing is HR's.
    expect(menu(ROLE.employee).documents).toEqual([
      '/me/profile/documents',
      '/me/profile/documents/shared',
      '/me/profile/sign',
      '/me/profile/signature',
    ]);
  });

  it('adds the team pages for a manager, without the attendance-admin ones', () => {
    const m = menu(ROLE.manager);
    // My team (CH-16): managers and heads with an employee record; HR without one and plain employees do not see it.
    expect(m['my-team']).toEqual(['/me/team']);
    expect(menu(ROLE.hr)['my-team']).toBeUndefined();
    expect(guardFor('/me/team')).toEqual({ team: true });
    // A named proxy (CH-15) without the manager role files requests for their people there too.
    const proxy = accessContext({ id: 'u', roles: ['employee'], employeeId: 'e1', actsFor: true }, allOn, {});
    expect(menu(proxy)['my-team']).toEqual(['/me/team']);
    expect(allows({ team: true }, ROLE.employee)).toBe(false);
    // Overtime: a line manager decides their team's pre-approvals and overtime slips.
    expect(m.attendance).toEqual([
      '/attendance',
      '/attendance/summary',
      '/attendance/from-home',
      '/attendance/visits',
      '/attendance/issues',
      '/attendance/fix',
      '/attendance/overtime',
    ]);
    expect(m.leave).toEqual(['/leave']);
    expect(m.schedules).toEqual(['/attendance/rosters', '/attendance/timesheets']);
    expect(m.expenses).toEqual(['/expenses', '/expenses/travel']);
    expect(m.hiring).toHaveLength(4);
    expect(m.performance).toHaveLength(3);
    for (const closed of ['overview', 'insights', 'employees', 'payroll', 'settings', 'reports', 'attendance-setup'])
      expect(m[closed], closed).toBeUndefined();
  });

  it('gives HR the whole company but no self-service pages without an employee record', () => {
    const m = menu(ROLE.hr);
    for (const own of ['home', 'my-attendance', 'time-off', 'timesheet', 'my-pay', 'my-claims', 'growth'])
      expect(m[own], own).toBeUndefined();
    expect(m.tasks).toEqual(['/tasks']);
    // Filing a grievance needs an employee record (the server refuses otherwise), so HR without one is not offered it.
    expect(m['ask-hr']).toEqual(['/me/help']);
    expect(m.employees).toContain('/relations/kye');
    // Documents: only Signing (what the company sent); their own documents need an employee record.
    expect(m.documents).toEqual(['/me/profile/sign']);
    expect(m.employees).not.toContain('/employees/signatures');
    // Signing is for those who sign (an employee record) or send (HR); an executive without a record has nothing there.
    expect(canOpen('/me/profile/sign?folder=waiting', ROLE.hr)).toBe(true);
    expect(canOpen('/me/profile/sign', ROLE.executive)).toBe(false);
    expect(canOpen('/me/profile/sign', ctxFor(['executive'], { employee: true }))).toBe(true);
    expect(canOpen('/me/profile/sign', ctxFor(['hr'], { featureOn: (f) => f !== 'documents' }))).toBe(false);
    expect(m['attendance-setup']).toEqual([
      '/settings/shifts',
      '/settings/devices',
      '/relations/devices',
      '/attendance/kiosks',
      '/settings/locations',
      '/attendance/remote',
      '/attendance/rules',
      '/attendance/penalties',
      '/attendance/upload',
    ]);
    expect(m.settings).toContain('/settings/holidays');
    expect(m.payroll).toContain('/payroll/reports');
    expect(m.group).toBeUndefined();
  });

  it('shows an executive the overview, insights and the company pages only', () => {
    expect(Object.keys(menu(ROLE.executive))).toEqual(['overview', 'approvals', 'tasks', 'ask-hr', 'directory', 'engage', 'insights']);
  });

  it('opens the report builder, not the report catalogue, to payroll admins (Pay master)', () => {
    expect(canOpen('/reports/builder', ROLE.payroll)).toBe(true);
    expect(canOpen('/reports', ROLE.payroll)).toBe(false);
    expect(canOpen('/reports/builder', ROLE.attendance)).toBe(false);
  });

  it('shows each specialist only their own area', () => {
    const p = menu(ROLE.payroll);
    // the Overview first, Pay changes; includes Employees without a shift (SEC-C-05), labour cost by cost centre, the salary
    // journal, Salary attendance, bank transfers, Additional SSF, Education fees and Project pay distribution (PR-26)
    // and Import salaries
    expect(p.payroll).toHaveLength(18);
    expect(p['payroll-setup']).toEqual([
      '/payroll/structures',
      '/payroll/festival',
      '/payroll/child-education',
      '/payroll/pay-matrix',
      '/payroll/allowances',
      '/payroll/opening-balances',
      '/payroll/rules',
      '/payroll/accounting',
      '/payroll/options',
    ]);
    expect(p.employees).toBeUndefined();
    expect(p.attendance).toBeUndefined();

    const a = menu(ROLE.attendance);
    expect(a.attendance).toHaveLength(12); // includes Punch review (SEC-B-05), Time requests, Night shifts, Attendance check and the Leave & time dashboard
    expect(a.leave).toEqual([
      '/leave',
      '/leave/history',
      '/leave/balances',
      '/leave/current-balances',
      '/leave/policies',
      '/leave/year-end',
      '/leave/sandwich-exceptions',
    ]);
    expect(a.schedules).toEqual(['/attendance/rosters', '/attendance/rotations', '/attendance/timesheets', '/attendance/projects']);
    // Shifts, terminals, phones and locations are HR-only routes (/settings, /relations): not offered.
    expect(a['attendance-setup']).toEqual([
      '/attendance/kiosks',
      '/attendance/remote',
      '/attendance/rules',
      '/attendance/penalties',
      '/attendance/upload',
    ]);
    expect(a.payroll).toBeUndefined();

    expect(Object.keys(menu(ROLE.recruiter))).toContain('hiring');
    expect(menu(ROLE.recruiter).employees).toBeUndefined();
  });

  it('gives contractor payments to HR and payroll administrators only, while the module is on', () => {
    const pages = ['/contractors', '/contractors/payments', '/contractors/reports'];
    const setup = ['/contractors/directory', '/contractors/rates'];
    for (const who of [ROLE.hr, ROLE.payroll, ROLE.admin]) {
      expect(menu(who)['contractor-payments']).toEqual(pages);
      expect(menu(who)['contractor-setup']).toEqual(setup);
      expect(canOpen('/contractors/payments/01934a2b', who)).toBe(true);
    }
    for (const who of [ROLE.employee, ROLE.manager, ROLE.attendance, ROLE.executive, ROLE.recruiter]) {
      expect(menu(who)['contractor-payments']).toBeUndefined();
      expect(canOpen('/contractors/payments/01934a2b', who)).toBe(false);
    }
    const off = ctxFor(['hr'], { featureOn: (k) => k !== 'contractors' });
    expect(menu(off)['contractor-payments']).toBeUndefined();
    expect(canOpen('/contractors', off)).toBe(false);
    expect(breadcrumbsFor('/contractors/payments/01934a2b', ROLE.hr).map((c) => c.to)).toContain('/contractors/payments');
  });

  it('adds the Group pages a group admin may open', () => {
    expect(menu(ROLE.groupAdmin).group).toEqual([
      '/group',
      '/group/people',
      '/group/reports',
      '/group/companies',
      '/group/access',
      '/group/transfers',
      '/group/policies',
    ]);
    expect(menu(ROLE.groupExecutive).group).toEqual(['/group', '/group/people', '/group/reports']);
    expect(menu(ROLE.admin).group).toBeUndefined();
  });

  it('leaves out pages of modules that are switched off', () => {
    const off = (key) => (k) => k !== key;
    expect(menu(ctxFor(['employee'], { employee: true, featureOn: off('expenses') }))['my-claims']).toBeUndefined();
    expect(menu(ctxFor(['employee', 'manager'], { employee: true, featureOn: off('expenses') })).expenses).toBeUndefined();
    expect(menu(ctxFor(['employee'], { employee: true, featureOn: off('performance') })).growth).toEqual(['/me/growth/learning']);
    expect(menu(ctxFor(['hr'], { featureOn: off('helpdesk') })).helpdesk).toBeUndefined();
    expect(menu(ctxFor(['hr'], { featureOn: off('helpdesk') }))['ask-hr']).toBeUndefined();
    // Grievances stay open to employees with the Help desk off (SEC-C-06), and so does resigning (audit 04 §13 B8).
    expect(menu(ctxFor(['employee'], { employee: true, featureOn: off('helpdesk') }))['ask-hr']).toEqual([
      '/me/help/grievances',
      '/me/help/leaving',
    ]);
    expect(menu(ctxFor(['employee'], { employee: true, featureOn: off('lifecycle') }))['ask-hr']).toEqual([
      '/me/help',
      '/me/help/grievances',
    ]);
  });

  it('never shows a page the person cannot open, and shows every menu page they can', () => {
    for (const [name, ctx] of Object.entries(ROLE)) {
      const shown = new Set(Object.values(menu(ctx)).flat());
      for (const s of SECTIONS)
        for (const m of s.modules) for (const p of m.pages) expect(shown.has(p.path), `${name} ${p.path}`).toBe(canOpen(p.path, ctx));
    }
  });
});

describe('canOpen', () => {
  it('needs the route guard and the page rule', () => {
    expect(canOpen('/attendance', ROLE.manager)).toBe(true);
    expect(canOpen('/attendance/exceptions', ROLE.manager)).toBe(false);
    expect(canOpen('/attendance/exceptions', ROLE.attendance)).toBe(true);
    expect(canOpen('/me/leave', ROLE.hr)).toBe(false);
    expect(canOpen('/approvals', ROLE.employee)).toBe(true);
  });
  it('opens one payslip for HR (from a pay run) but not the payslip list', () => {
    expect(canOpen('/me/payslips/01934a2b-7c3d', ROLE.hr)).toBe(true);
    expect(canOpen('/me/payslips', ROLE.hr)).toBe(false);
  });
  it('follows the rules of the page above a record', () => {
    expect(canOpen('/employees/abc', ROLE.hr)).toBe(true);
    expect(canOpen('/employees/abc', ROLE.manager)).toBe(false);
    expect(canOpen('/payroll/runs/abc', ROLE.payroll)).toBe(true);
    expect(canOpen('/tasks/board-1', ctxFor(['employee'], { employee: true, featureOn: (k) => k !== 'tasks' }))).toBe(false);
  });
  it('shows the org chart only to the people the org chart setting lets in', () => {
    expect(canOpen('/people/org-chart', ROLE.employee)).toBe(true);
    const kept = accessContext({ id: 'u', roles: ['employee'], employeeId: 'e1', orgChart: false }, allOn, {});
    expect(canOpen('/people/org-chart', kept)).toBe(false);
    expect(canOpen('/people', kept)).toBe(true);
    expect(menu(kept).directory).toEqual(['/people']);
    expect(canOpen('/people/org-chart', accessContext({ id: 'u', roles: ['hr'], orgChart: true }, allOn, {}))).toBe(true);
  });
});

describe('landingPath', () => {
  it('starts people with an employee record on their own day', () => {
    expect(landingPath(ROLE.employee)).toBe('/');
    expect(landingPath(ROLE.manager)).toBe('/');
  });
  it('starts each role without a record where its work is', () => {
    expect(landingPath(ROLE.hr)).toBe('/overview');
    expect(landingPath(ROLE.admin)).toBe('/overview');
    expect(landingPath(ROLE.executive)).toBe('/insights');
    expect(landingPath(ROLE.payroll)).toBe('/payroll');
    expect(landingPath(ROLE.attendance)).toBe('/attendance');
    expect(landingPath(ROLE.recruiter)).toBe('/hiring');
    expect(landingPath(ctxFor(['manager']))).toBe('/approvals');
    expect(landingPath(ROLE.groupExecutive)).toBe('/group');
    expect(landingPath(ROLE.groupAdmin)).toBe('/overview');
    expect(landingPath(ctxFor([], { group: { hub: true, startGroup: true } }))).toBe('/group/companies');
    expect(landingPath(ctxFor([], { group: { hub: true, transfer: true } }))).toBe('/group/transfers');
  });
  it('never lands on a page that is closed or switched off', () => {
    expect(landingPath(ctxFor(['recruiter'], { featureOn: (k) => k !== 'hiring' }))).toBe('/people');
    expect(landingPath(ROLE.nobody)).toBe('/people');
    for (const ctx of Object.values(ROLE)) {
      const to = landingPath(ctx);
      if (to !== '/') expect(canOpen(to, ctx), to).toBe(true);
    }
  });
});

describe('breadcrumbs, titles and siblings', () => {
  it('names the module above a page that has siblings', () => {
    expect(breadcrumbsFor('/attendance/exceptions', ROLE.hr)).toEqual([{ label: 'Attendance', to: '/attendance' }]);
    expect(breadcrumbsFor('/settings/shifts', ROLE.hr)).toEqual([{ label: 'Attendance setup', to: '/settings/shifts' }]);
    expect(breadcrumbsFor('/overview', ROLE.hr)).toEqual([]);
  });
  it('leaves out a crumb that would repeat the heading', () => {
    expect(pageTitle(findPage('/employees').page)).toBe('Employees');
    expect(breadcrumbsFor('/employees', ROLE.hr)).toEqual([]);
    expect(breadcrumbsFor('/employees/onboarding', ROLE.hr)).toEqual([{ label: 'Employees', to: '/employees' }]);
    expect(breadcrumbsFor('/attendance', ROLE.hr)).toEqual([{ label: 'Attendance', to: '/attendance' }]);
  });
  it('leads from a record back to its list', () => {
    expect(breadcrumbsFor('/employees/abc', ROLE.hr)).toEqual([{ label: 'Employees', to: '/employees' }]);
    expect(breadcrumbsFor('/payroll/runs/abc', ROLE.payroll)).toEqual([
      { label: 'Payroll', to: '/payroll/overview' },
      { label: 'Pay runs', to: '/payroll' },
    ]);
    expect(breadcrumbsFor('/me/payslips/abc', ROLE.employee)).toEqual([{ label: 'Payslips', to: '/me/payslips' }]);
    expect(breadcrumbsFor('/tasks/b1', ROLE.employee)).toEqual([{ label: 'Tasks', to: '/tasks' }]);
    // HR opens a payslip from a pay run; the payslip list is not theirs, so no crumb leads there.
    expect(breadcrumbsFor('/me/payslips/abc', ROLE.hr)).toEqual([]);
  });
  it('finds a page with or without a trailing slash, and record pages by pattern', () => {
    expect(findPage('/attendance/')?.page.path).toBe('/attendance');
    expect(findPage('/nowhere')).toBeNull();
    expect(findPage('/employees/onboarding')?.record).toBeUndefined();
    expect(findPage('/employees/abc')?.record).toBe(true);
    expect(findPage('/me/payslips/tax')?.record).toBeUndefined();
    expect(RECORD_PAGES.every((r) => findPage(r.parent))).toBe(true);
  });
  it('uses the long title for the heading when there is one', () => {
    expect(pageTitle(findPage('/attendance/exceptions').page)).toBe('Attendance exceptions');
    expect(pageTitle(findPage('/approvals').page)).toBe('Approvals');
  });
  it('offers the visible siblings of a page', () => {
    expect(siblingsOf('/leave/history', ROLE.manager).map((p) => p.path)).toEqual(['/leave']);
    expect(siblingsOf('/leave', ROLE.attendance)).toHaveLength(7);
  });
});

describe('searchEntries (command palette)', () => {
  const find = (ctx, word) =>
    searchEntries(ctx)
      .filter((e) => [e.label, e.description, ...e.keywords].join(' ').toLowerCase().includes(word))
      .map((e) => e.path);
  it('finds pages by the words people use', () => {
    expect(find(ROLE.employee, 'salary')).toContain('/me/payslips');
    expect(find(ROLE.hr, 'salary')).toContain('/payroll');
    expect(find(ROLE.hr, 'add employee')).toContain('/employees');
    expect(find(ROLE.hr, 'payslip')).toContain('/payroll');
  });
  it('offers only pages the person can open', () => {
    expect(find(ROLE.executive, 'leave')).not.toContain('/me/leave');
    for (const [name, ctx] of Object.entries(ROLE))
      for (const e of searchEntries(ctx)) expect(canOpen(e.path, ctx), `${name} ${e.path}`).toBe(true);
  });
  it('includes the account pages', () => {
    expect(find(ROLE.hr, 'password')).toContain('/me/profile/security');
  });
});

describe('paletteFilter', () => {
  const actions = searchEntries(ROLE.hr).map((e) => ({
    id: e.id,
    label: e.label,
    description: e.description,
    keywords: e.keywords,
    group: e.group,
  }));
  const ids = (q) => paletteFilter(q, actions).flatMap((g) => g.actions.map((a) => a.id));
  it('needs every word, in any field', () => {
    expect(ids('add employee')).toContain('/employees');
    expect(ids('leave balance')).toContain('/leave/balances');
    expect(ids('zzz')).toEqual([]);
  });
  it('puts pages whose name matches first', () => {
    expect(ids('payroll')[0]).toBe('/payroll/overview');
    expect(ids('holidays')[0]).toBe('/settings/holidays');
  });
  it('groups the results without the group field on each action', () => {
    const groups = paletteFilter('', actions);
    expect(groups.length).toBeGreaterThan(3);
    expect(groups[0].actions[0].group).toBeUndefined();
    expect(groups.reduce((n, g) => n + g.actions.length, 0)).toBe(actions.length);
  });
});
