import { describe, expect, it } from 'vitest';
import { NAV_ICONS } from '../components/nav/navIcons';
import { accessContext, ALL_SECTIONS, canOpen, findPage } from './navigation';
import {
  canOpenEntry,
  PLANNED_BASE,
  plannedEntry,
  planItem,
  RIGO,
  RIGO_ENTRIES,
  rigoBreadcrumbs,
  rigoEntryAt,
  rigoSearchEntries,
  rigoTitle,
  pickRigoItem,
  sidebarParts,
  visibleRigo,
} from './rigoNav';

const allOn = () => true;
const ctxFor = (roles, { employee = false, featureOn = allOn, group = {} } = {}) =>
  accessContext({ id: 'u', roles, employeeId: employee ? 'e1' : null }, featureOn, group);
const ROLE = {
  employee: ctxFor(['employee'], { employee: true }),
  manager: ctxFor(['employee', 'manager'], { employee: true }),
  hr: ctxFor(['hr']),
  admin: ctxFor(['admin']),
  payroll: ctxFor(['payroll_admin']),
  attendance: ctxFor(['attendance_admin']),
  executive: ctxFor(['executive']),
};
const strip = (p) => p.split(/[?#]/)[0];
const moduleIds = (ctx) => visibleRigo(ctx).map((m) => m.id);

describe('the HR menu laid out as RigoHR lays it out', () => {
  it("keeps Rigo's rail order", () => {
    expect(RIGO.map((m) => m.label)).toEqual([
      'Core HR',
      'Leave & time',
      'Payroll',
      'Tasks',
      'Travel',
      'Shift schedule',
      'Performance',
      'Training',
      'Admin',
    ]);
  });
  it('opens Core HR, Leave & Time and Payroll on Overview, Operation and Options', () => {
    for (const id of ['core-hr', 'leave-time', 'payroll'])
      expect(
        RIGO.find((m) => m.id === id).areas.map((a) => a.label),
        id,
      ).toEqual(['Overview', 'Operation', 'Options']);
  });
  it('gives every module an icon that exists', () => {
    for (const m of RIGO) expect(NAV_ICONS[m.icon], m.id).toBeTruthy();
  });
  it('names every item, with no item twice in a group', () => {
    for (const m of RIGO)
      for (const a of m.areas)
        for (const g of a.groups) {
          const labels = g.items.map((i) => i.label);
          expect(new Set(labels).size, `${a.id} ${g.label}`).toBe(labels.length);
          for (const i of g.items) expect(i.label.trim(), a.id).toBeTruthy();
        }
  });
  it("leaves Rigo's brand out of the labels", () => {
    for (const { item } of RIGO_ENTRIES) expect(item.label, item.id).not.toMatch(/rigo/i);
  });
  it('opens an Empora page from every working item', () => {
    for (const { item } of RIGO_ENTRIES.filter((e) => !e.item.planned)) expect(findPage(strip(item.href)), item.href).toBeTruthy();
  });
  it('names the plan item behind every planned screen (or why there is none), with what it will do', () => {
    for (const e of RIGO_ENTRIES.filter((x) => x.item.planned)) {
      expect(e.item.href.startsWith(`${PLANNED_BASE}/`), e.item.id).toBe(true);
      if (e.item.notPlanned) expect(e.item.plan, e.item.id).toBeUndefined();
      else expect(planItem(e.item.plan), `${e.item.id} ${e.item.plan}`).toBeTruthy();
      expect(e.item.desc, e.item.id).toBeTruthy();
      expect(plannedEntry(e.item.id)).toBe(e);
    }
  });
  it('loses no HR page: every management page of the old menu has a place in the new one', () => {
    const inRigo = new Set(RIGO_ENTRIES.filter((e) => !e.item.planned).map((e) => strip(e.item.href)));
    const hrSections = ['people', 'time', 'pay', 'talent', 'analytics', 'admin'];
    const wanted = ALL_SECTIONS.filter((s) => hrSections.includes(s.id)).flatMap((s) =>
      s.modules.flatMap((m) => m.pages.map((p) => p.path)),
    );
    for (const p of [...wanted, '/overview']) expect(inRigo.has(p), p).toBe(true);
  });
});

describe('who sees what', () => {
  it('shows an employee no HR menu: their own work is above it', () => {
    expect(moduleIds(ROLE.employee)).toEqual([]);
  });
  it('gives HR the HR modules', () => {
    for (const id of ['core-hr', 'leave-time', 'payroll', 'admin']) expect(moduleIds(ROLE.hr), id).toContain(id);
  });
  it('gives a payroll administrator Payroll but not Core HR', () => {
    expect(moduleIds(ROLE.payroll)).toContain('payroll');
    expect(moduleIds(ROLE.payroll)).not.toContain('core-hr');
  });
  it('keeps the dashboard for an executive, under Core HR', () => {
    expect(visibleRigo(ROLE.executive).find((m) => m.id === 'core-hr')?.areas[0].groups[0].items[0].href).toBe('/overview');
  });
  it('never lists an item the person cannot open', () => {
    for (const ctx of Object.values(ROLE))
      for (const m of visibleRigo(ctx))
        for (const a of m.areas)
          for (const g of a.groups)
            for (const item of g.items) {
              if (item.planned) continue;
              expect(canOpen(item.href, ctx), item.href).toBe(true);
            }
  });
  it('keeps planned screens to the people of their module', () => {
    const planned = RIGO_ENTRIES.find((e) => e.item.planned && e.module.id === 'payroll');
    if (!planned) return;
    expect(canOpenEntry(planned, ROLE.payroll)).toBe(true);
    expect(canOpenEntry(planned, ROLE.employee)).toBe(false);
  });
});

describe('sidebar, titles, breadcrumbs and search', () => {
  it('puts the own work first, the HR menu next, contractors and the group last', () => {
    const hr = sidebarParts(ROLE.hr);
    expect(hr.top.flatMap((s) => s.modules.map((m) => m.id))).not.toContain('overview');
    expect(hr.rigo.length).toBeGreaterThan(0);
    expect(hr.bottom.map((s) => s.id)).toContain('contractors');
    const groupAdmin = sidebarParts(ctxFor(['admin'], { group: { hub: true, view: true, admin: true } }));
    expect(groupAdmin.bottom.map((s) => s.id)).toContain('group');
  });
  it('finds the item of an address, a planned screen and a record', () => {
    const first = RIGO_ENTRIES.find((e) => !e.item.planned && !/[?#]/.test(e.item.href));
    expect(rigoEntryAt(first.item.href)?.item.href).toBe(first.item.href);
    const planned = RIGO_ENTRIES.find((e) => e.item.planned);
    if (planned) expect(rigoEntryAt(planned.item.href)).toBe(planned);
    expect(rigoEntryAt('/employees/123')?.module.id).toBe('core-hr');
    expect(rigoEntryAt('/me/leave')).toBeNull();
  });
  it("titles a page with Rigo's name only when one item opens it", () => {
    const counts = new Map();
    for (const e of RIGO_ENTRIES.filter((x) => !x.item.planned)) counts.set(strip(e.item.href), (counts.get(strip(e.item.href)) ?? 0) + 1);
    const single = RIGO_ENTRIES.find((e) => !e.item.planned && !/[?#]/.test(e.item.href) && counts.get(e.item.href) === 1);
    if (single) expect(rigoTitle(single.item.href)).toBe(single.item.label);
    const shared = [...counts].find(([p, n]) => n > 1 && !RIGO_ENTRIES.some((e) => e.item.href === p));
    if (shared) expect(rigoTitle(shared[0])).toBeNull();
  });
  it('leads back to the module and the group', () => {
    const e = RIGO_ENTRIES.find((x) => x.module.id === 'payroll' && x.area.id === 'payroll/operation' && !x.item.planned);
    const crumbs = rigoBreadcrumbs(strip(e.item.href), '', ROLE.hr);
    expect(crumbs[0].label).toBe('Payroll');
  });
  it('finds items by their Rigo names, shown in sentence case', () => {
    const entries = rigoSearchEntries(ROLE.hr);
    const list = entries.find((e) => e.label === 'Employee list');
    expect(list).toBeTruthy();
    expect(list.keywords).toContain('Employee List');
    expect(new Set(entries.map((e) => e.id)).size).toBe(entries.length);
  });
  it('keeps the chosen item marked on a page it shares with another', () => {
    const shared = RIGO_ENTRIES.filter((e) => !e.item.planned && strip(e.item.href) === '/attendance' && !/[?#]/.test(e.item.href));
    expect(shared.length).toBeGreaterThan(1);
    const later = shared[shared.length - 1];
    expect(rigoEntryAt('/attendance')).toBe(shared[0]);
    pickRigoItem(later.item.id);
    expect(rigoEntryAt('/attendance')).toBe(later);
    pickRigoItem(null);
    expect(rigoEntryAt('/attendance')).toBe(shared[0]);
  });
  it('places Shift Schedule › Dashboard at the per-shift arrivals of the Overview', () => {
    expect(rigoEntryAt('/overview', '#arrivals')?.module.id).toBe('shift-schedule');
    expect(rigoEntryAt('/overview')?.module.id).toBe('core-hr');
  });
});

describe('a page opened in one chosen view', () => {
  it('takes the name of the menu item that opens that view', () => {
    expect(rigoTitle('/leave/balances', '?view=openings')).toBe('Opening leaves and workdays');
    expect(rigoTitle('/leave/balances', '?view=month-end')).toBe('Leave adjustment');
  });
});
