import { describe, expect, it } from 'vitest';
import { exitCsvName, exitFiltered, exitListParams, exitTab, periodStatus, tabLabel } from './exitList';

const F = { status: 'open', filter: '', search: '', lwdFrom: '', lwdTo: '', when: '', branchId: '', orgUnitId: '', level: '', page: 1 };

describe('exits list (EV-10)', () => {
  it('reads the tab, with the older status values', () => {
    expect(exitTab('declined')).toBe('declined');
    expect(exitTab('completed')).toBe('left');
    expect(exitTab('all')).toBe('open');
    expect(exitTab('nonsense')).toBe('open');
  });

  it('sends only well-formed filters, and a stage only on the in-progress tab', () => {
    expect(exitListParams(F, '', 50)).toEqual({ tab: 'open', page: 1, pageSize: 50 });
    const p = exitListParams(
      { ...F, filter: 'overdue', lwdFrom: '2026-01-01', lwdTo: 'bad', when: 'future', branchId: 'b1', level: 'Officer', page: '3' },
      'sita',
      25,
    );
    expect(p).toEqual({
      tab: 'open',
      page: 3,
      pageSize: 25,
      search: 'sita',
      stage: 'overdue',
      lwdFrom: '2026-01-01',
      when: 'future',
      branchId: 'b1',
      level: 'Officer',
    });
    expect(exitListParams({ ...F, status: 'left', filter: 'overdue', when: 'later' }, '', 50)).toEqual({
      tab: 'left',
      page: 1,
      pageSize: 50,
    });
  });

  it('knows when filters are in use', () => {
    expect(exitFiltered(F)).toBe(false);
    expect(exitFiltered({ ...F, search: '  ' })).toBe(false);
    expect(exitFiltered({ ...F, when: 'past' })).toBe(true);
    expect(exitFiltered({ ...F, orgUnitId: 'u1' })).toBe(true);
  });

  it('labels tabs, pay periods and CSV files', () => {
    expect(tabLabel('left', { left: 523 })).toBe('Left (523)');
    expect(tabLabel('declined', null)).toBe('Declined and cancelled');
    expect(periodStatus('future')).toMatchObject({ label: 'Future', tone: 'info' });
    expect(periodStatus(null)).toBeNull();
    expect(exitCsvName('rehired')).toBe('exits-rehired.csv');
    expect(exitCsvName('completed')).toBe('exits-left.csv');
  });
});
