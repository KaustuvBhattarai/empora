/**
 * The HR menu, laid out as RigoHR lays it out, so HR people who know Rigo find everything where they expect it.
 *
 * Shape (lib/rigoMenu.data.js, kept in step with docs/rigo-parity/menu-map.md): modules (Core HR, Leave & Time,
 * Payroll, …) → areas (Overview, Operation, Options; Shift Schedule has its own tabs) → groups (Rigo's headings) →
 * items. An item either opens an Empora page (`to`) or, when Empora does not have that screen yet, a "planned" page
 * that names the plan item building it (`plan`). Several items may open the same page.
 *
 * This is a layer over lib/navigation: the pages, their addresses and access rules stay there, so an item is shown
 * exactly when its page opens for this person. Pure data and functions (no React); unit-tested in rigoNav.test.js.
 */
import { AREA } from './access';
import { allows, canOpen, findPage, guardFor, isStaff, SECTIONS, visibleNav } from './navigation';
import { PLAN_ITEMS, RIGO_MENU } from './rigoMenu.data';
import { sentenceCase } from './sentenceCase';

export const PLANNED_BASE = '/planned';

/** Who sees a module's planned items (working items follow their page's own rules). */
const MODULE_RULES = {
  'core-hr': { roles: ['hr'] },
  'leave-time': { roles: AREA.attendance },
  payroll: { roles: AREA.payroll },
  tasks: { features: ['tasks'] },
  travel: { roles: ['manager', 'hr'], features: ['expenses'] },
  'shift-schedule': { roles: AREA.attendance },
  performance: { roles: ['manager', 'hr'], features: ['performance'] },
  training: { roles: ['manager', 'hr'], features: ['learning'] },
  admin: { roles: ['hr'] },
};

const MODULE_ICONS = {
  'core-hr': 'coreHr',
  'leave-time': 'leaveTime',
  payroll: 'payroll',
  tasks: 'tasks',
  travel: 'travel',
  'shift-schedule': 'shiftSchedule',
  performance: 'performance',
  training: 'training',
  admin: 'settings',
};

export function slugify(s) {
  return String(s)
    .toLowerCase()
    .replace(/&/g, ' and ')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

function stripPath(path) {
  const p = String(path ?? '/').split(/[?#]/)[0] || '/';
  return p.length > 1 ? p.replace(/\/+$/, '') : p;
}

/**
 * The menu with ids, the address each item opens and its module's rule filled in. Labels are shown in sentence case
 * (UX-017: "Employee list", not Rigo's "Employee List"); `rigoLabel` keeps Rigo's own wording for search. Ids come
 * from the wording, lower-cased, so they are the same either way.
 */
export const RIGO = RIGO_MENU.map((m) => {
  const used = new Set();
  return {
    ...m,
    label: sentenceCase(m.label),
    icon: MODULE_ICONS[m.id] ?? 'overview',
    rule: MODULE_RULES[m.id] ?? { roles: ['hr'] },
    areas: m.areas.map((a) => ({
      ...a,
      label: sentenceCase(a.label),
      id: `${m.id}/${a.id}`,
      groups: a.groups.map((g, gi) => ({
        ...g,
        label: sentenceCase(g.label),
        id: `${m.id}/${a.id}/${gi}`,
        items: g.items.map((it) => {
          let s = `${m.id}--${a.id}--${slugify(it.label)}`;
          for (let n = 2; used.has(s); n += 1) s = `${m.id}--${a.id}--${slugify(it.label)}-${n}`;
          used.add(s);
          return {
            ...it,
            label: sentenceCase(it.label),
            rigoLabel: it.label,
            id: s,
            planned: !it.to,
            href: it.to ?? `${PLANNED_BASE}/${s}`,
          };
        }),
      })),
    })),
  };
});

/** Every item with where it sits: `{ item, group, area, module }`, in menu order. */
export const RIGO_ENTRIES = RIGO.flatMap((module) =>
  module.areas.flatMap((area) => area.groups.flatMap((group) => group.items.map((item) => ({ item, group, area, module })))),
);

const BY_ID = new Map(RIGO_ENTRIES.map((e) => [e.item.id, e]));
const BY_PATH = new Map();
for (const e of RIGO_ENTRIES) {
  if (e.item.planned) continue;
  const p = stripPath(e.item.href);
  if (!BY_PATH.has(p)) BY_PATH.set(p, []);
  BY_PATH.get(p).push(e);
}

/** The planned item at /planned/<id>, or null. */
export function plannedEntry(id) {
  const e = BY_ID.get(id);
  return e && e.item.planned ? e : null;
}

/** The plan item behind a planned screen: `{ id, title, phase, size }`, or null when the plan does not list it. */
export function planItem(id) {
  return id && PLAN_ITEMS[id] ? { id, ...PLAN_ITEMS[id] } : null;
}

// Pages everyone finds at the top of the sidebar (approvals, the company feed, surveys): in the HR menu they are shown
// only to the people the module is for, so a payroll administrator gets no Core HR made of company pages alone.
const TOP_SECTIONS = ['start', 'me', 'company'];
// Shown inside the HR menu (Core HR › Overview) or at the end (Group), not at the top.
const NOT_AT_TOP = ['overview', 'group'];
const TOP_PATHS = new Set(
  SECTIONS.filter((s) => TOP_SECTIONS.includes(s.id)).flatMap((s) =>
    s.modules.filter((m) => !NOT_AT_TOP.includes(m.id)).flatMap((m) => m.pages.map((pg) => pg.path)),
  ),
);

// Pages that serve the people of several modules (the report builder: HR, and payroll admins for Pay master): in the HR
// menu they show under a module only to the people that module is for.
const SHARED_PATHS = new Set(['/reports/builder']);

/** Whether this person can open what the item leads to. */
export function canOpenEntry(e, ctx) {
  if (e.item.planned) return allows(guardFor(PLANNED_BASE), ctx) && allows(e.module.rule, ctx);
  const path = stripPath(e.item.href);
  if ((TOP_PATHS.has(path) || SHARED_PATHS.has(path)) && !allows(e.module.rule, ctx)) return false;
  return canOpen(e.item.href, ctx);
}

/**
 * The Rigo-style menu for this person: modules → areas → groups → items, with what they cannot open left out. Only
 * for people with a management role: an employee's own work is in the sections above it.
 */
export function visibleRigo(ctx) {
  if (!isStaff(ctx)) return [];
  return RIGO.map((module) => ({
    ...module,
    areas: module.areas
      .map((area) => ({
        ...area,
        groups: area.groups
          .map((group) => ({ ...group, items: group.items.filter((item) => canOpenEntry({ item, group, area, module }, ctx)) }))
          .filter((g) => g.items.length > 0),
      }))
      .filter((a) => a.groups.length > 0),
  })).filter((m) => m.areas.length > 0);
}

// The item last chosen from the menu, the panel or the command palette. Several items can open the same page (Core HR
// › Overview and Shift Schedule › Dashboard both open /overview); the one you chose stays marked, not the first one.
const PICKED_KEY = 'hj-rigo-picked';
let picked = null;
try {
  picked = globalThis.sessionStorage?.getItem(PICKED_KEY) ?? null;
} catch {
  picked = null;
}

/** Remember the item chosen (its id), so the sidebar and breadcrumbs follow it on a page it shares with others. */
export function pickRigoItem(id) {
  picked = id ?? null;
  try {
    if (picked) globalThis.sessionStorage?.setItem(PICKED_KEY, picked);
    else globalThis.sessionStorage?.removeItem(PICKED_KEY);
  } catch {
    // Private windows may refuse storage; the choice then lasts until the page is reloaded.
  }
}

/**
 * The item an address belongs to: the item last chosen, when it opens this address; else the one whose link is
 * exactly this address (query included); else the first item opening this page; else (for a record such as one
 * employee) the item of the list above it. Null when the page is not in the HR menu (self-service pages, for example).
 */
export function rigoEntryAt(pathname, search = '') {
  const p = stripPath(pathname);
  const full = `${p}${search ?? ''}`;
  const chosen = picked ? BY_ID.get(picked) : null;
  if (
    chosen &&
    !chosen.item.planned &&
    (chosen.item.href === full || (stripPath(chosen.item.href) === p && !/[?#]/.test(chosen.item.href)))
  )
    return chosen;
  const exact = RIGO_ENTRIES.find((e) => e.item.href === full);
  if (exact) return exact;
  if (p.startsWith(`${PLANNED_BASE}/`)) return plannedEntry(p.slice(PLANNED_BASE.length + 1));
  const on = BY_PATH.get(p);
  if (on) return on[0];
  const hit = findPage(p);
  if (hit?.record) return BY_PATH.get(stripPath(hit.parent.path))?.[0] ?? null;
  return null;
}

/**
 * The heading for a page reached from the HR menu: Rigo's name for it, when exactly one item opens this page (when
 * several do, such as Current, Monthly and Annual Leave Balances, the page keeps its own title). Null otherwise.
 */
export function rigoTitle(pathname, search = '') {
  const p = stripPath(pathname);
  // An item that opens a page in one chosen view (its address carries the view) names that view.
  const viewItem = search ? RIGO_ENTRIES.find((e) => e.item.href === `${p}${search}`) : null;
  if (viewItem) return viewItem.item.label;
  const exact = RIGO_ENTRIES.find((e) => e.item.href === `${p}${search ?? ''}` && !/[?#]/.test(e.item.href));
  const on = BY_PATH.get(p) ?? [];
  if (exact && on.length === 1) return exact.item.label;
  if (!search && on.length === 1 && !/[?#]/.test(on[0].item.href)) return on[0].item.label;
  return null;
}

/** The first item of a list this person can open, as a link target. */
function firstOpen(entries, ctx) {
  const e = entries.find((x) => canOpenEntry(x, ctx));
  return e ? e.item.href : null;
}

/** Breadcrumbs for a page in the HR menu: the module, then the group (Rigo's heading). Null when not in the menu, or none open. */
export function rigoBreadcrumbs(pathname, search, ctx) {
  const at = rigoEntryAt(pathname, search);
  if (!at) return null;
  const crumbs = [];
  const moduleTo = firstOpen(
    RIGO_ENTRIES.filter((e) => e.module.id === at.module.id),
    ctx,
  );
  if (moduleTo) crumbs.push({ label: at.module.label, to: moduleTo });
  const label = at.group.label ?? (at.area.groups.length > 1 || at.area.groups[0].items.length > 1 ? at.area.label : null);
  if (label) {
    const groupTo = firstOpen(
      at.group.items.map((item) => ({ ...at, item })),
      ctx,
    );
    if (groupTo) crumbs.push({ label, to: groupTo });
  }
  // None this person can follow (an employee on Signing, which the HR menu also links to): the page's own trail.
  return crumbs.length ? crumbs : null;
}

/** Every item this person can open, for the command palette (searchable by Rigo's names). */
export function rigoSearchEntries(ctx) {
  return RIGO_ENTRIES.filter((e) => canOpenEntry(e, ctx)).map(({ item, group, area, module }) => ({
    id: `rigo:${item.id}`,
    path: item.href,
    label: item.label,
    group: module.label,
    where: [area.label, group.label].filter(Boolean).join(' · '),
    description: item.planned ? `${item.desc ?? ''} Not in Empora yet.`.trim() : (item.desc ?? ''),
    icon: module.icon,
    // Rigo's own wording stays searchable ("Employee List" finds "Employee list"; the palette ignores case anyway).
    keywords: [item.rigoLabel, module.label, area.label, group.label, ...(item.keywords ?? [])].filter(Boolean),
  }));
}

// ---------------------------------------------------------------- the sidebar

/**
 * The sidebar for this person, top to bottom: their own work and the company pages (lib/navigation), the HR menu
 * laid out as Rigo lays it out, then the parts Rigo does not have (contractor payments, the group of companies).
 */
export function sidebarParts(ctx) {
  const start = SECTIONS.find((s) => s.id === 'start');
  const top = visibleNav(
    ctx,
    SECTIONS.filter((s) => TOP_SECTIONS.includes(s.id)).map((s) =>
      s.id === 'start' ? { ...s, modules: s.modules.filter((m) => !NOT_AT_TOP.includes(m.id)) } : s,
    ),
  );
  const bottom = visibleNav(ctx, [
    SECTIONS.find((s) => s.id === 'contractors'),
    { id: 'group', label: 'Group', modules: start.modules.filter((m) => m.id === 'group') },
  ]);
  return { top, rigo: visibleRigo(ctx), bottom };
}
