import { describe, expect, it } from 'vitest';
import { changeText, componentTable, groupTable, inUnit, scopeOptions, varianceTable } from './payAnalytics';

const series = (values, change = null, pct = null) => ({ values, change, pct });
const comps = (g) => ({
  basic: series([210000, 72000]),
  gross: series([g, 100000], 100000 - g, g ? Math.floor(((100000 - g) / g) * 10000 + 0.5) / 100 : null),
  taxes: series([7000, 3000], -4000, -57.14),
  rf: series([14000, 4800]),
  other: series([14000, 4200]),
  net: series([245000, 88000]),
});
const pa = {
  months: [
    { key: '2083-04', label: 'Shrawan 2083' },
    { key: '2083-05', label: 'Bhadra 2083' },
  ],
  components: [
    { key: 'basic', label: 'Basic Salary' },
    { key: 'gross', label: 'Gross Salary' },
    { key: 'taxes', label: 'Taxes' },
    { key: 'rf', label: 'RF Deduction' },
    { key: 'other', label: 'Other Deduction' },
    { key: 'net', label: 'Net Pay' },
  ],
  organization: { id: null, label: 'Organisation', components: comps(280000) },
  branches: [{ id: 'b1', label: 'Head office', components: comps(280000) }],
  departments: [
    { id: 'd1', label: 'Engineering', components: comps(200000) },
    { id: null, label: 'No department', components: comps(80000) },
  ],
};

describe('pay analytics', () => {
  it('puts rupees in thousands or lakhs with two decimals, halves up, like the CSV', () => {
    expect(inUnit(280000, 'thousands')).toBe(280);
    expect(inUnit(1234567.89, 'lakhs')).toBe(12.35);
    expect(inUnit(500, 'lakhs')).toBe(0.01);
    expect(inUnit(-180000, 'lakhs')).toBe(-1.8);
    expect(inUnit(null, 'lakhs')).toBeNull();
  });

  it('gives a fall a down arrow and a negative percentage', () => {
    expect(changeText(-180000, -64.29, 'thousands')).toBe('↓ -180 (-64.29%)');
    expect(changeText(2500, null, 'thousands')).toBe('↑ 2.5');
    expect(changeText(0, 0, 'thousands')).toBe('→ 0 (0%)');
    expect(changeText(null, null, 'thousands')).toBeNull();
  });

  it('builds each chart table from the same figures', () => {
    const c = componentTable(pa, 'department:d1', 'thousands');
    expect(c.rows.map((r) => r.label)).toEqual(['Gross Salary', 'Net Pay', 'Other Deduction', 'RF Deduction', 'Taxes']);
    expect(c.rows[0].values).toEqual([200, 100]);
    expect(componentTable(pa, 'department:none', 'lakhs').rows[0].values).toEqual([0.8, 1]);
    expect(groupTable(pa, pa.departments, 'net', 'lakhs').rows.map((r) => r.values)).toEqual([
      [2.45, 0.88],
      [2.45, 0.88],
    ]);
    const v = varianceTable(pa, 'thousands');
    expect(v.rows[1]).toMatchObject({ label: 'Gross Salary', values: [280, 100], change: -180, pct: -64.29 });
    expect(varianceTable(pa, 'thousands', 'gross').rows.map((r) => r.label)).toEqual(['Engineering', 'No department']);
  });

  it('offers the organisation, each branch and each department as the scope', () => {
    const o = scopeOptions(pa);
    expect(o[0]).toEqual({ value: 'organization', label: 'Organisation' });
    expect(o[2].items.map((i) => i.value)).toEqual(['department:d1', 'department:none']);
  });
});
