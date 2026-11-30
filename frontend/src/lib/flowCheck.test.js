import { describe, expect, it } from 'vitest';
import { checkQuery, checkState, flowsForPerson, levelCells, planSummary } from './flowCheck';

describe('the approval check', () => {
  it('names each state with a tone', () => {
    expect(checkState('ok')).toMatchObject({ label: 'OK', tone: 'success' });
    expect(checkState('hr').label).toBe('Falls back to HR');
    expect(checkState('nobody').tone).toBe('danger');
    expect(checkState('odd').tone).toBe('neutral');
  });
  it('shows three levels', () => {
    const row = { steps: [{ approvers: ['Asha', 'Bikash'] }, { approvers: [] }] };
    expect(levelCells(row)).toEqual(['Asha, Bikash', 'Nobody', '—']);
  });
  it('sends only the filters that are set', () => {
    expect(checkQuery({ objectType: 'leave_request', branchId: null, state: '' })).toEqual({ objectType: 'leave_request' });
  });
});

describe('the migration from Rigo', () => {
  it('sums up the plan', () => {
    const plan = { types: [{ people: 200 }, { people: 50 }], flowCount: 7 };
    expect(planSummary(plan)).toBe('2 request types, 250 employee chains: 7 flows besides the default chains.');
    expect(planSummary(null)).toBe('');
  });
  it('filters flows by person', () => {
    const fl = [{ id: 'a' }, { id: 'b' }];
    expect(flowsForPerson(fl, null)).toEqual(fl);
    expect(flowsForPerson(fl, new Set(['b']))).toEqual([{ id: 'b' }]);
  });
});
