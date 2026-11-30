import { describe, expect, it } from 'vitest';
import { STARTERS, starterDefinition } from './reportStarters';

const payMaster = STARTERS.find((s) => s.key === 'pay-master');
const ds = {
  key: 'salary_assignments',
  columns: ['name', 'emp_code', 'ein', 'gender', 'tax_status', 'designation', 'branch', 'pay_basic', 'pay_hra'].map((key) => ({ key })),
};

describe('starting reports', () => {
  it('build the pay master on the salary assignments with every pay head', () => {
    expect(starterDefinition(payMaster, [ds])).toEqual({
      dataset: 'salary_assignments',
      columns: ['name', 'emp_code', 'ein', 'gender', 'tax_status', 'designation', 'branch', 'pay_basic', 'pay_hra'],
      filters: [],
      sort: null,
      includeExited: false,
    });
  });
  it('are not offered without their dataset', () => {
    expect(starterDefinition(payMaster, [{ key: 'employees', columns: [] }])).toBeNull();
  });
  it('keep to 30 columns', () => {
    const many = { ...ds, columns: [...ds.columns, ...Array.from({ length: 40 }, (_, i) => ({ key: `pay_h${i}` }))] };
    expect(starterDefinition(payMaster, [many]).columns).toHaveLength(30);
  });
});
