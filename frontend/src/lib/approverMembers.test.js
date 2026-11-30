import { describe, expect, it } from 'vitest';
import {
  isSeveral,
  memberFromValue,
  memberOptions,
  membersFromValues,
  memberText,
  memberValue,
  severalProblem,
  severalText,
} from './approverMembers';

const lk = {
  users: [
    { value: 'u1', label: 'Asha' },
    { value: 'u2', label: 'Bikash' },
  ],
  groups: [{ value: 'g1', label: 'Plant supervisors' }],
};

describe('members of a step of several approvers', () => {
  it('round-trips each kind through one multi-select value', () => {
    const members = [
      { kind: 'manager' },
      { kind: 'branch_head' },
      { kind: 'role', role: 'hr' },
      { kind: 'user', userId: 'u1' },
      { kind: 'group', groupId: 'g1' },
    ];
    for (const m of members) expect(memberFromValue(memberValue(m))).toEqual(m);
  });
  it('drops unknown values and repeats', () => {
    expect(memberFromValue('pos:ceo')).toBeNull();
    expect(memberFromValue('role:owner')).toBeNull();
    expect(memberFromValue('user:')).toBeNull();
    expect(memberFromValue('nonsense')).toBeNull();
    expect(membersFromValues(['user:u1', 'user:u1', 'pos:manager', 'bad'])).toEqual([{ kind: 'user', userId: 'u1' }, { kind: 'manager' }]);
  });
  it('offers positions and roles always, people and groups when there are some', () => {
    expect(memberOptions({}).map((g) => g.group)).toEqual(['Positions', 'Roles']);
    expect(memberOptions(lk).map((g) => g.group)).toEqual(['Positions', 'Roles', 'People', 'Groups']);
  });
});

describe('how the step reads', () => {
  it('says "or" when any one decides and "and" when all must', () => {
    const any = { kind: 'any', members: [{ kind: 'user', userId: 'u1' }, { kind: 'branch_head' }] };
    expect(severalText(any, lk)).toBe('Asha or Branch head');
    expect(severalText({ ...any, kind: 'all' }, lk)).toBe('Asha and Branch head');
    expect(memberText({ kind: 'group', groupId: 'g1' }, lk)).toBe('Group: Plant supervisors');
    expect(isSeveral(any)).toBe(true);
    expect(isSeveral({ kind: 'manager' })).toBe(false);
  });
  it('needs two to ten approvers', () => {
    expect(severalProblem({ kind: 'any', members: [{ kind: 'manager' }] })).toMatch(/at least two/);
    expect(severalProblem({ kind: 'any', members: [{ kind: 'manager' }, { kind: 'manager2' }] })).toBeNull();
    const many = Array.from({ length: 11 }, (_, i) => ({ kind: 'user', userId: `u${i}` }));
    expect(severalProblem({ kind: 'all', members: many })).toMatch(/At most 10/);
    expect(severalProblem({ kind: 'manager' })).toBeNull();
  });
});
