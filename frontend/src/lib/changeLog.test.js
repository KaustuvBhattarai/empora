import { describe, expect, it } from 'vitest';
import { changeLines, logActionLabel, logActions, logFiltered, logParams, streamOf } from './changeLog';

describe('change log', () => {
  it('falls back to employee records for an unknown stream', () => {
    expect(streamOf('settings')).toBe('settings');
    expect(streamOf('anything')).toBe('records');
    expect(logActions('nope').map((a) => a.value)).toEqual(['add', 'edit', 'delete']);
  });

  it('names actions per stream, and makes an unknown one readable', () => {
    expect(logActionLabel('signins', 'login_failed')).toBe('Sign-in failed');
    expect(logActionLabel('settings', 'update')).toBe('Changed');
    expect(logActionLabel('signins', 'session_revoke')).toBe('Session revoke');
    expect(logActionLabel('records', null)).toBe('—');
  });

  it('sends only the filters that are set, and the employee and branch for records only', () => {
    const f = { stream: 'records', from: '2026-07-17', to: '', employeeId: 'e1', branchId: 'b1', section: '', action: 'edit', page: '2' };
    expect(logParams(f, 50)).toEqual({
      stream: 'records',
      page: 2,
      pageSize: 50,
      from: '2026-07-17',
      employeeId: 'e1',
      branchId: 'b1',
      action: 'edit',
    });
    expect(logParams({ ...f, stream: 'signins', page: 0 }, 25)).toEqual({
      stream: 'signins',
      page: 1,
      pageSize: 25,
      from: '2026-07-17',
      action: 'edit',
    });
  });

  it('tells when a filter is set', () => {
    expect(logFiltered({ stream: 'settings', page: 3 })).toBe(false);
    expect(logFiltered({ section: 'Roles' })).toBe(true);
  });

  it('shortens a long list of changes', () => {
    const changes = Array.from({ length: 6 }, (_, i) => ({ field: `f${i}`, from: null, to: String(i) }));
    expect(changeLines(changes, 4)).toEqual({ lines: changes.slice(0, 4), more: 2 });
    expect(changeLines(null)).toEqual({ lines: [], more: 0 });
  });
});
