import { describe, expect, it } from 'vitest';
import {
  actionLabel,
  changeParams,
  changesFiltered,
  changeViewOf,
  historyParams,
  initiatedLabel,
  requestStatus,
  requestStatusOf,
  viewTabLabel,
} from './changeRequests';

describe('profile change requests', () => {
  it('reads the view and status, with General and Waiting as defaults', () => {
    expect(changeViewOf('critical')).toBe('critical');
    expect(changeViewOf('x')).toBe('general');
    expect(requestStatusOf('all')).toBe('all');
    expect(requestStatusOf('')).toBe('pending');
    expect(viewTabLabel('critical', { critical: 4 })).toBe('Critical (4)');
    expect(viewTabLabel('general')).toBe('General');
  });

  it('builds the queries from the filters that are set', () => {
    const f = { view: 'critical', status: 'approved', page: 2, from: '2026-11-01', employeeId: '', action: 'edit', initiatedBy: 'self' };
    expect(changeParams(f, 25)).toEqual({
      view: 'critical',
      status: 'approved',
      page: 2,
      pageSize: 25,
      from: '2026-11-01',
      action: 'edit',
      initiatedBy: 'self',
    });
    expect(historyParams({ section: 'bank' }, 50)).toEqual({ view: 'general', page: 1, pageSize: 50, section: 'bank' });
    expect(changesFiltered({ view: 'critical', status: 'all', page: 3 })).toBe(false);
    expect(changesFiltered({ section: 'bank' })).toBe(true);
  });

  it('names actions, who started a change and statuses', () => {
    expect(actionLabel('delete')).toBe('Delete');
    expect(actionLabel(null)).toBe('—');
    expect(initiatedLabel('admin')).toBe('Admin');
    expect(requestStatus('rejected')).toEqual({ label: 'Not approved', tone: 'danger' });
    expect(requestStatus('pending').tone).toBe('warning');
  });
});
