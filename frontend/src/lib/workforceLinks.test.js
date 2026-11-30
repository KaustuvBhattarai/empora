import { describe, expect, it } from 'vitest';
import { listParams, DEFAULTS } from './employeeList';
import { celebrationsIn, countShare, jobStatusPath, movesPath, requestPath } from './workforceLinks';

const params = (path) => Object.fromEntries(new URL(path, 'http://x').searchParams);

describe('Core HR dashboard links (CH-21)', () => {
  it('opens the employees list on a job status slice, Probation and Not set included', () => {
    expect(params(jobStatusPath({ key: 'c1', categoryId: 'c1' }))).toEqual({ status: 'active', workerCategoryId: 'c1' });
    const probation = params(jobStatusPath({ key: 'probation' }));
    expect(probation.workerCategoryId).toBe('probation');
    // The list sends Probation and Not set as the job status, not as a category id.
    const sent = listParams({ ...DEFAULTS, ...probation }, '', 50);
    expect(sent.jobStatus).toBe('probation');
    expect(sent.workerCategoryId).toBeUndefined();
  });

  it('opens joiners and leavers of the last 30 days whatever their status now', () => {
    const last30 = { from: '2026-11-01', to: '2026-11-30' };
    expect(params(movesPath('hires', last30))).toEqual({ status: 'all', joinedFrom: '2026-11-01', joinedTo: '2026-11-30' });
    expect(params(movesPath('separated', last30))).toEqual({ status: 'all', exitedFrom: '2026-11-01', exitedTo: '2026-11-30' });
  });

  it('opens a request row on its kind; a row with no request type opens nothing', () => {
    expect(params(requestPath({ key: 'leave', kinds: ['leave_request'] }))).toEqual({ view: 'tracker', objectType: 'leave_request' });
    expect(requestPath({ key: 'leave', kinds: ['leave_request'] }).startsWith('/approvals?')).toBe(true);
    expect(params(requestPath({ key: 'other', kinds: ['x'] }))).toEqual({ view: 'tracker' });
    expect(requestPath({ key: 'allowance', kinds: [] })).toBeUndefined();
    expect(requestPath({ key: 'grievance', kinds: [] })).toBe('/relations');
  });

  it('writes a count with its share and filters celebrations by period', () => {
    expect(countShare(32, 229)).toBe('32 (13.97%)');
    expect(countShare(0, 0)).toBe('0 (0%)');
    const people = [{ daysAway: 0 }, { daysAway: 1 }, { daysAway: 5 }, { daysAway: 7 }];
    expect(celebrationsIn(people, 'today')).toHaveLength(1);
    expect(celebrationsIn(people, 'tomorrow')).toHaveLength(1);
    expect(celebrationsIn(people, 'week')).toHaveLength(4);
    expect(celebrationsIn(people, 'all')).toHaveLength(4);
  });
});
