import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { ALL_SECTIONS, findPage, guardFor, RECORD_PAGES, ROUTE_GUARDS } from './navigation';

/**
 * The menu (lib/navigation), the routes (App.jsx) and the hubs (pages/hubs.jsx) must describe the same pages. These
 * tests read the two files as text, so they run without rendering anything.
 */
const app = readFileSync(new URL('../App.jsx', import.meta.url), 'utf8');
const hubs = readFileSync(new URL('../pages/hubs.jsx', import.meta.url), 'utf8');

const hubPaths = [...hubs.matchAll(/\{ path: '([^']+)', element:/g)].map((m) => m[1]);
const appPaths = [...app.matchAll(/path="([^"]+)"/g)].map((m) => m[1]);
const guardCalls = [...app.matchAll(/guard\('([^']+)'/g)].map((m) => m[1]);
const menuPaths = ALL_SECTIONS.flatMap((s) => s.modules.flatMap((m) => m.pages.map((p) => p.path)));

describe('menu, routes and hubs agree', () => {
  it('finds every hub page in the menu, with its title and description', () => {
    expect(hubPaths.length).toBeGreaterThan(80);
    for (const p of hubPaths) {
      const hit = findPage(p);
      expect(hit, p).toBeTruthy();
      expect(hit.record, p).toBeUndefined();
    }
  });
  it('routes every menu page, either in a hub or as a page of its own', () => {
    for (const p of menuPaths) expect(hubPaths.includes(p) || appPaths.includes(p), p).toBe(true);
  });
  it('guards every guarded route with an entry of the guard table, and uses every entry', () => {
    for (const g of guardCalls) expect(Object.keys(guardFor(g)).length, g).toBeGreaterThan(0);
    for (const g of ROUTE_GUARDS) expect(guardCalls.includes(g.path), g.path).toBe(true);
  });
  it('has a route for every record page', () => {
    for (const r of RECORD_PAGES) expect(appPaths, r.path).toContain(r.path);
  });
  it('keeps the addresses of the earlier layout as redirects', () => {
    for (const old of ['/hr/dashboard', '/manager/approvals', '/hr/settings', '/me/data']) expect(app).toContain(`'${old}'`);
  });
});
