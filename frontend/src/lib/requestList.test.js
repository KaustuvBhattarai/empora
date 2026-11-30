import { describe, expect, it } from 'vitest';
import { REQUEST_STATES, requestQuery } from './requestList';

describe('request list', () => {
  it('has the states of the request list tabs', () => {
    expect(REQUEST_STATES.map((s) => s.label)).toEqual(['Pending', 'Approved', 'Rejected', 'Posted', 'All']);
  });
  it('sends only the filters that are set', () => {
    expect(requestQuery({ type: '', state: 'posted', from: '2026-08-01', to: '', branchId: 'b1', orgUnitId: '' })).toEqual({
      state: 'posted',
      from: '2026-08-01',
      branchId: 'b1',
    });
    expect(requestQuery({})).toEqual({ state: 'all' });
  });
});
