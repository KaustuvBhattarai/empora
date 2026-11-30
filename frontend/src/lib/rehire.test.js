import { describe, expect, it } from 'vitest';
import { canRehire, rehireBody, rehireMissing, rehireStatus, splitUnit } from './rehire';

describe('rehire', () => {
  it('is offered only on a completed exit that is not rehired or on its way', () => {
    expect(canRehire({ status: 'completed' })).toBe(true);
    expect(canRehire({ status: 'accepted' })).toBe(false);
    expect(canRehire({ status: 'completed', rehired_on: '2026-11-01' })).toBe(false);
    expect(canRehire({ status: 'completed', rehire_pending: true })).toBe(false);
    expect(rehireStatus({ rehired_on: '2026-11-01' })).toEqual({ tone: 'success', label: 'Rehired' });
    expect(rehireStatus({ rehire_pending: true }).label).toBe('Rehire pending');
    expect(rehireStatus({ status: 'completed' })).toBeNull();
  });

  it('splits a unit into department and sub department', () => {
    const units = [
      { id: 'd', parent_id: null },
      { id: 's', parent_id: 'd' },
    ];
    expect(splitUnit(units, 's')).toEqual({ departmentId: 'd', subId: 's' });
    expect(splitUnit(units, 'd')).toEqual({ departmentId: 'd', subId: null });
    expect(splitUnit(units, 'x')).toEqual({ departmentId: null, subId: null });
  });

  it('asks for what RigoHR requires and sends the most specific unit', () => {
    const f = { rehireDate: '2026-12-01', jobLevel: ' Officer ', designationId: 'des', branchId: 'b', departmentId: 'd', subId: 's' };
    expect(rehireMissing(f, false)).toEqual([]);
    expect(rehireMissing(f, true)).toEqual(['job status']);
    expect(rehireMissing({}, false)).toEqual(['rehire date', 'level', 'job title', 'branch', 'department']);
    expect(rehireBody({ ...f, letterNumber: ' 12/083 ', note: '' })).toEqual({
      rehireDate: '2026-12-01',
      jobLevel: 'Officer',
      designationId: 'des',
      branchId: 'b',
      orgUnitId: 's',
      letterNumber: '12/083',
    });
  });
});
