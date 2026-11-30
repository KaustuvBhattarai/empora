import { describe, expect, it } from 'vitest';
import { grantsLabel, holderOptions, rightsLabel, rightsOf, roleBody, roleChanges, roleReady, toggleRight } from './customRoles';

const CATALOGUE = {
  groups: [
    { key: 'module', label: 'Module rights' },
    { key: 'admin', label: 'Administrative rights' },
  ],
  rights: [
    { key: 'core_hr', group: 'module', label: 'Core HR, complete', grants: ['hr'] },
    { key: 'payroll', group: 'module', label: 'Payroll', grants: ['payroll_admin'] },
    { key: 'leave_time', group: 'module', label: 'Leave and time', grants: ['attendance_admin'] },
    { key: 'administration', group: 'admin', label: 'Administration', grants: ['admin'] },
  ],
};

describe('custom roles', () => {
  it('splits the catalogue into Rigo’s two steps', () => {
    expect(rightsOf(CATALOGUE, 'module').map((r) => r.key)).toEqual(['core_hr', 'payroll', 'leave_time']);
    expect(rightsOf(CATALOGUE, 'admin').map((r) => r.key)).toEqual(['administration']);
    expect(rightsOf(null, 'admin')).toEqual([]);
  });

  it('names the built-in roles a set of rights gives, and ignores unknown rights', () => {
    expect(grantsLabel(CATALOGUE, ['payroll', 'core_hr', 'forged'])).toBe('HR, Payroll admin');
    expect(rightsLabel(CATALOGUE, ['leave_time', 'payroll'])).toBe('Payroll, Leave and time');
    expect(grantsLabel(CATALOGUE, [])).toBe('');
  });

  it('toggles a right and keeps the catalogue order', () => {
    expect(toggleRight(CATALOGUE, ['leave_time'], 'core_hr', true)).toEqual(['core_hr', 'leave_time']);
    expect(toggleRight(CATALOGUE, ['core_hr', 'leave_time'], 'core_hr', false)).toEqual(['leave_time']);
  });

  it('sends rights only when creating, and needs a name and a right', () => {
    expect(roleBody({ name: ' Payroll desk ', description: ' ', rights: ['payroll'] })).toEqual({
      name: 'Payroll desk',
      description: null,
      rights: ['payroll'],
    });
    expect(roleBody({ id: 'r', name: 'Desk', description: 'Pay', rights: ['payroll'] })).toEqual({ name: 'Desk', description: 'Pay' });
    expect(roleReady({ name: 'Desk', rights: [] })).toBe(false);
    expect(roleReady({ name: ' ', rights: ['payroll'] })).toBe(false);
    expect(roleReady({ name: 'Desk', rights: ['payroll'] })).toBe(true);
  });

  it('offers active people who do not hold the role yet', () => {
    const users = [
      { id: 'b', name: 'Bina', email: 'b@x.np', status: 'active' },
      { id: 'a', name: 'Anil', email: 'a@x.np', status: 'active' },
      { id: 'c', name: 'Chet', email: 'c@x.np', status: 'disabled' },
    ];
    expect(holderOptions(users, { holders: [{ id: 'b' }] })).toEqual([{ value: 'a', label: 'Anil (a@x.np)' }]);
  });

  it('works out what to add and take away from a person’s picks', () => {
    expect(roleChanges(['r1', 'r2'], ['r2', 'r3'])).toEqual({ add: ['r3'], remove: ['r1'] });
    expect(roleChanges([], [])).toEqual({ add: [], remove: [] });
  });
});
