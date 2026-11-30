import { describe, expect, it } from 'vitest';
import { LIST_DEFAULTS, listQuery, listSummary } from './milestones';

describe('milestone lists (CH-17)', () => {
  it('sends the window for every list but expired contracts', () => {
    expect(listQuery('expired_contract', LIST_DEFAULTS)).toEqual({ kind: 'expired_contract' });
    expect(listQuery('contract_end', { ...LIST_DEFAULTS, within: '45' })).toEqual({ kind: 'contract_end', days: 45 });
    expect(listQuery('retirement', { ...LIST_DEFAULTS, within: 'x' })).toEqual({ kind: 'retirement', days: 30 });
  });

  it('sends the months for service, or a range instead of the window', () => {
    expect(listQuery('service', { ...LIST_DEFAULTS, months: '6' })).toEqual({ kind: 'service', days: 30, months: 6 });
    expect(listQuery('service', { ...LIST_DEFAULTS, months: '3', monthsTo: '12' })).toEqual({ kind: 'service', months: 3, monthsTo: 12 });
    // A range that ends before it starts is ignored.
    expect(listQuery('service', { ...LIST_DEFAULTS, months: '6', monthsTo: '2' })).toEqual({ kind: 'service', days: 30, months: 6 });
  });

  it('passes the branch and department filters', () => {
    expect(listQuery('expired_contract', { ...LIST_DEFAULTS, branchId: 'b1', orgUnitId: 'u1' })).toEqual({
      kind: 'expired_contract',
      branchId: 'b1',
      orgUnitId: 'u1',
    });
  });

  it('says what the list holds', () => {
    expect(listSummary('service', { months: 1, days: 30 })).toBe('People completing 1 month of service in the next 30 days');
    expect(listSummary('service', { months: 3, monthsTo: 12 })).toBe('People with 3 to 12 months of service today');
    expect(listSummary('contract_end', { days: 60 })).toBe('Contracts ending in the next 60 days');
  });
});
