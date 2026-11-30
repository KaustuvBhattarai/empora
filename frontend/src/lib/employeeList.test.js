import { describe, expect, it } from 'vitest';
import { DEFAULTS, exportColumns, listParams, moreInUse, statusOf } from './employeeList';

describe('employee list filters (CH-4)', () => {
  it("sends Rigo's filters that are set, and only well-formed dates", () => {
    const f = { ...DEFAULTS, jobLevel: 'Officer', workerCategoryId: 'c1', province: 'Bagmati', cluster: ' ', joinedFrom: '2026-13' };
    expect(listParams(f, 'EHKU005', 50)).toEqual({
      page: 1,
      pageSize: 50,
      sort: 'code',
      order: 'asc',
      search: 'EHKU005',
      status: 'active',
      jobLevel: 'Officer',
      workerCategoryId: 'c1',
      province: 'Bagmati',
    });
  });

  it('asks for retired people, everyone without a status, and falls back to active', () => {
    expect(listParams({ ...DEFAULTS, status: 'retired' }, '', 25).status).toBe('retired');
    expect(listParams({ ...DEFAULTS, status: 'all' }, '', 25)).not.toHaveProperty('status');
    expect(listParams({ ...DEFAULTS, status: 'gone' }, '', 25).status).toBe('active');
  });

  it('counts the filters under More filters', () => {
    expect(moreInUse({ ...DEFAULTS, jobLevel: 'Officer', businessUnit: 'HKU', gender: 'female' })).toBe(2);
  });

  it('downloads the columns shown', () => {
    expect(exportColumns(['name', 'level', 'place', 'status'])).toBe(
      'emp_code,name_en,name_ne,alt_code,job_level,designation,branch,department,status',
    );
    expect(exportColumns(['name', 'regionCluster', 'nope'])).toBe('emp_code,name_en,name_ne,alt_code,province,cluster');
  });

  it('shows Retired for someone who left by retirement', () => {
    expect(statusOf({ status: 'exited', retired: true })).toBe('retired');
    expect(statusOf({ status: 'exited', retired: false })).toBe('exited');
  });
});
