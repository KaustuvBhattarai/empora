import { describe, expect, it } from 'vitest';
import { requestKinds, teamTree, teamViews } from './myTeam';

const p = (id, name, manager_id = null) => ({ id, name_en: name, manager_id });

describe('teamViews', () => {
  it('always offers direct reports and the head views only when there is someone in them', () => {
    expect(teamViews({ direct: 2, branch: 0, department: 0 })).toEqual([{ value: 'direct', label: 'Direct reports 2' }]);
    expect(teamViews({ direct: 0, branch: 14, department: 3 }).map((v) => v.value)).toEqual(['direct', 'branch', 'department']);
    expect(teamViews()).toEqual([{ value: 'direct', label: 'Direct reports 0' }]);
  });
  it('offers a proxy the people they file for, and direct reports only when they have some', () => {
    expect(teamViews({ direct: 0, branch: 0, department: 0, proxied: 3 })).toEqual([{ value: 'proxied', label: 'People I file for 3' }]);
    expect(teamViews({ direct: 1, proxied: 2 }).map((v) => v.value)).toEqual(['direct', 'proxied']);
  });
});

describe('requestKinds', () => {
  const kinds = [{ value: 'leave' }, { value: 'time' }, { value: 'ot' }];
  it('limits a proxy to the scopes HR gave them', () => {
    expect(requestKinds(kinds, undefined)).toBe(kinds);
    expect(requestKinds(kinds, ['leave', 'attendance']).map((k) => k.value)).toEqual(['leave', 'time']);
    expect(requestKinds(kinds, ['overtime']).map((k) => k.value)).toEqual(['ot']);
  });
});

describe('teamTree', () => {
  it('puts people under their manager when the manager is listed, otherwise at the top', () => {
    const rows = [p('s', 'Sita', 'r'), p('r', 'Ram', 'boss'), p('h', 'Hari', 'r'), p('g', 'Gita')];
    expect(teamTree(rows).map(({ person, depth }) => `${depth}:${person.name_en}`)).toEqual(['0:Gita', '0:Ram', '1:Hari', '1:Sita']);
  });
  it('places everyone once, even in a reporting loop', () => {
    const rows = [p('a', 'A', 'b'), p('b', 'B', 'a'), p('c', 'C', 'c')];
    const out = teamTree(rows);
    expect(out.map((x) => x.person.id).sort()).toEqual(['a', 'b', 'c']);
    expect(out.find((x) => x.person.id === 'a').depth).toBe(0);
  });
});
