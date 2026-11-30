import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { REPORT_PRESETS, RIGO_RECORD_REPORTS, catalogueText, presetByKey } from './reportPresets';

// RigoHR's Employee Record Reports launcher, in its order (chapter 03, table A2).
const RIGO_23 = [
  'Statistics',
  'Attrition',
  'Promotion Evaluation',
  'Personal Records',
  'Branch Movement',
  'Additional Documents',
  'Employee Count',
  'Religion and Ethnicity',
  'Education',
  'Trainings',
  'Birthdays and Anniversaries',
  'Nominee',
  'Health and Emergency Contact',
  'Joining Records',
  'Service Period - PMS',
  'Education Record - PMS',
  'Reference',
  'Experience',
  'Legacy Performance Scores',
  'Address Report',
  'Professional Licence Register',
  'Current Status',
  'Family Report',
];

// The catalogue's entry keys, read from the page (its entries are built inside the component).
const page = readFileSync(new URL('./ReportsPage.jsx', import.meta.url), 'utf8');
const catalogue = new Set([...page.matchAll(/key: '([a-z-]+)'/g)].map((m) => m[1]));

const presetEntries = REPORT_PRESETS.map((p) => ({
  key: `preset-${p.key}`,
  title: p.title,
  desc: p.desc,
  category: 'People',
  rigo: p.rigo,
}));

describe("RigoHR's report names", () => {
  it('maps each of the 23 record reports to a catalogue entry or a preset, or says why not', () => {
    expect(RIGO_RECORD_REPORTS.map((r) => r.name)).toEqual(RIGO_23);
    const waiting = [];
    for (const r of RIGO_RECORD_REPORTS) {
      if (r.report) expect(catalogue.has(r.report), r.name).toBe(true);
      else if (r.preset) expect(presetByKey(r.preset), r.name).not.toBeNull();
      else if (!r.notNeeded && !r.unused) waiting.push(`${r.name} (${r.waiting})`);
    }
    // Only these wait for their own items; the test fails if another report loses its place.
    expect(waiting).toEqual(['Reference (RP-18)', 'Legacy Performance Scores (RP-22)']);
  });

  it("finds an entry when HR searches by RigoHR's name", () => {
    const find = (needle) => presetEntries.filter((e) => catalogueText(e).includes(needle.toLowerCase())).map((e) => e.key);
    expect(find('Joining')).toContain('preset-joining-records');
    expect(find('Employee Joining Records')).toEqual(['preset-joining-records']);
    expect(find('Current status')).toContain('preset-current-status');
    expect(find('Promotion')).toContain('preset-promotion-evaluation');
    expect(find('Branch movement')).toContain('preset-branch-movement');
    expect(find('Service Period - PMS')).toEqual(['preset-service-period']);
    // Catalogue entries carry RigoHR's name too.
    expect(catalogueText({ key: 'headcount-on-date', title: 'Headcount on a date', desc: '', category: 'People' })).toContain(
      'employee count',
    );
  });

  it('opens each preset with a full definition, Joining records on last BS month', () => {
    for (const p of REPORT_PRESETS) {
      const d = p.definition('2026-11-30');
      expect(d.columns.length, p.key).toBeGreaterThan(0);
      expect(new Set(d.columns).size, p.key).toBe(d.columns.length);
      expect(['current', 'left', 'everyone'], p.key).toContain(d.scope);
    }
    // 30 Nov 2026 is 14 Mangsir 2083, so last month is Kartik 2083.
    expect(presetByKey('joining-records').definition('2026-11-30').filters).toEqual([
      { column: 'join_date', op: 'gte', value: '2026-10-18' },
      { column: 'join_date', op: 'lte', value: '2026-11-16' },
    ]);
    // Baishakh looks back to Chaitra of the year before.
    expect(presetByKey('joining-records').definition('2026-04-20').filters[0].value).toBe('2026-03-15');
    expect(presetByKey('nope')).toBeNull();
  });
});
