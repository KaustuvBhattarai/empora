import { describe, expect, it } from 'vitest';
import { approvalTypeFor, eventListParams, eventsFiltered, eventState, eventStateOf, lineValue, stateTabLabel } from './careerEvents';

const F = { state: 'waiting', from: '', to: '', employeeId: '', category: '', branchId: '', orgUnitId: '', page: 1 };

describe('employee events register (EV-9)', () => {
  it('reads the state tab', () => {
    expect(eventStateOf('applied')).toBe('applied');
    expect(eventStateOf('approved')).toBe('waiting');
    expect(eventState('waiting')).toMatchObject({ label: 'Waiting', tone: 'warning' });
    expect(stateTabLabel('declined', { declined: 2 })).toBe('Declined (2)');
    expect(stateTabLabel('applied')).toBe('Applied');
  });

  it('sends only well-formed filters', () => {
    expect(eventListParams(F, 50)).toEqual({ state: 'waiting', page: 1, pageSize: 50 });
    expect(eventListParams({ ...F, state: 'applied', from: '2026-01-01', to: 'x', category: 'transfer', page: '2' }, 25)).toEqual({
      state: 'applied',
      page: 2,
      pageSize: 25,
      from: '2026-01-01',
      category: 'transfer',
    });
    expect(eventsFiltered(F)).toBe(false);
    expect(eventsFiltered({ ...F, branchId: 'b' })).toBe(true);
  });

  it('knows which approval chain an event goes through', () => {
    expect(approvalTypeFor('transfer', {}, true)).toBe('transfer');
    expect(approvalTypeFor('transfer', {}, false)).toBeNull();
    expect(approvalTypeFor('note', {}, true)).toBeNull();
    expect(approvalTypeFor('separation', { separationType: 'termination' }, true)).toBe('termination');
    expect(approvalTypeFor('separation', { separationType: 'resignation' }, true)).toBe('separation');
  });

  it('shows dates in before and after in the page format', () => {
    const fmt = (d) => `BS ${d}`;
    expect(lineValue('2026-05-01', fmt)).toBe('BS 2026-05-01');
    expect(lineValue('Birgunj', fmt)).toBe('Birgunj');
    expect(lineValue(null, fmt)).toBe('—');
  });
});
