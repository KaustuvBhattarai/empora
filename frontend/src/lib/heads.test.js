import { describe, expect, it } from 'vitest';
import { headActions, headBody, headForm, headFormReady, headQuery, headState } from './heads';

describe('head appointments', () => {
  it('words states as Rigo does', () => {
    expect(headState('requested')).toEqual({ label: 'Requested', tone: 'warning' });
    expect(headState('in_force').label).toBe('Approved');
    expect(headState('ended').label).toBe('Completed');
    expect(headState('odd')).toEqual({ label: 'odd', tone: 'neutral' });
  });

  it('offers edit and delete while waiting, complete once approved', () => {
    expect(headActions({ status: 'requested' })).toEqual({ edit: true, withdraw: true, complete: false });
    expect(headActions({ status: 'approved', completionEnd: null })).toEqual({ edit: false, withdraw: false, complete: true });
    expect(headActions({ status: 'approved', completionEnd: '2026-12-01' }).complete).toBe(false);
    expect(headActions({ status: 'completed' })).toEqual({ edit: false, withdraw: false, complete: false });
  });

  it('builds the query of a tab', () => {
    expect(headQuery('branch', { q: 'ram', kind: '' })).toEqual({ scope: 'branch', q: 'ram' });
    expect(headQuery('history', { branchId: 'b1', kind: 'acting' })).toEqual({ view: 'history', branchId: 'b1', kind: 'acting' });
  });

  it('sends the place under its own key and empty text as null', () => {
    const f = { ...headForm('unit'), placeId: 'u1', employeeId: 'e1', startDate: '2026-12-01', reason: '  ', note: ' Board ' };
    expect(headFormReady(f)).toBe(true);
    expect(headBody(f)).toEqual({
      scope: 'unit',
      branchId: null,
      orgUnitId: 'u1',
      employeeId: 'e1',
      kind: 'regular',
      reason: null,
      startDate: '2026-12-01',
      endDate: null,
      letterNo: null,
      note: 'Board',
    });
    expect(headBody({ ...f, file: { id: 'f1' } }).fileId).toBe('f1');
    expect(headFormReady(headForm('branch'))).toBe(false);
  });
});
