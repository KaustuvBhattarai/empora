import { describe, expect, it } from 'vitest';

/**
 * Every page and component loads, and every name it imports from our own modules is really exported there. The test
 * runner turns `import { x } from './y'` into a property read, so a misspelt or missing export would only show up as
 * `undefined` in the browser; this test reads each import line and checks the name against the module it names.
 */
const SKIP = /(\.test\.jsx?|\/main\.jsx)$/;
const sources = Object.fromEntries(
  Object.entries(import.meta.glob('./**/*.{js,jsx}', { query: '?raw', import: 'default', eager: true })).filter(
    ([path]) => !SKIP.test(path),
  ),
);
const loaders = import.meta.glob('./**/*.{js,jsx}');

const IMPORT = /(import|export)\s+(?:([\w$]+)\s*,?\s*)?(?:\{([^}]*)\})?\s*from\s*['"]([^'"]+)['"]/g;

/** './pages/a/B.jsx' + '../../api' → './api/index.js', or null when it is not one of our modules. */
export function resolve(from, spec) {
  let base;
  if (spec.startsWith('@/')) base = `./${spec.slice(2)}`;
  else if (spec.startsWith('.')) {
    const parts = from.split('/').slice(0, -1);
    for (const piece of spec.split('/')) {
      if (piece === '..') parts.pop();
      else if (piece !== '.') parts.push(piece);
    }
    base = parts.join('/');
  } else return null;
  return [base, `${base}.js`, `${base}.jsx`, `${base}/index.js`, `${base}/index.jsx`].find((p) => p in loaders) ?? null;
}

/** [{ from, name, target }] for each name a module takes from one of our own modules. */
export function importedNames(from, code) {
  const out = [];
  for (const [, kind, def, names, spec] of code.matchAll(IMPORT)) {
    const target = resolve(from, spec);
    if (!target) continue;
    if (def && kind === 'import') out.push({ from, name: 'default', target });
    for (const raw of (names ?? '').split(',')) {
      const name = raw
        .trim()
        .split(/\s+as\s+/)[0]
        .trim();
      if (name) out.push({ from, name, target });
    }
  }
  return out;
}

describe('module imports', () => {
  it('reads named, default and re-exported names', () => {
    const code = "import A, {\n  b,\n  c as d,\n} from '../../api';\nexport { e } from '@/lib/format';\nimport z from 'react';\n";
    const found = importedNames('./pages/p/Q.jsx', code).map((i) => `${i.name}@${i.target}`);
    expect(found).toEqual(['default@./api/index.js', 'b@./api/index.js', 'c@./api/index.js', 'e@./lib/format.js']);
  });

  it('every page module loads', async () => {
    const pages = Object.keys(sources).filter((p) => p.startsWith('./pages/'));
    expect(pages.length).toBeGreaterThan(50);
    for (const page of pages) await expect(loaders[page](), page).resolves.toBeTruthy();
  }, 120_000);

  it('every imported name is exported by the module it comes from', async () => {
    const wanted = Object.entries(sources).flatMap(([from, code]) => importedNames(from, code));
    expect(wanted.length).toBeGreaterThan(500);
    const modules = {};
    const missing = [];
    for (const { from, name, target } of wanted) {
      modules[target] ??= await loaders[target]();
      if (!(name in modules[target])) missing.push(`${from}: '${name}' is not exported by ${target}`);
    }
    expect(missing).toEqual([]);
  }, 120_000);
});
