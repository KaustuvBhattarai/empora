import { describe, expect, it } from 'vitest';
import { clashSentence, teamClash, teamOf } from './clash';

const TODAY = '2026-11-29'; // 13 Mangsir 2083

const off = (employeeId, nameEn, status = 'approved') => ({ employeeId, nameEn, status, type: 'AL', halfDay: false });
const DAYS = [
  { date: '2026-12-02', off: [off('ram', 'Ram Thapa')] },
  { date: '2026-12-03', off: [off('sita', 'Sita Sharma', 'pending'), off('ram', 'Ram Thapa')] },
  { date: '2026-12-04', off: [off('sita', 'Sita Sharma', 'pending'), off('ram', 'Ram Thapa'), off('gita', 'Gita Rai', 'pending')] },
  { date: '2026-12-05', off: [off('sita', 'Sita Sharma', 'pending')] },
];

describe('teamClash', () => {
  it('lists the others off on the requested days, without the requester', () => {
    const c = teamClash(DAYS, { requesterId: 'sita', from: '2026-12-03', to: '2026-12-05' });
    expect(c.people).toEqual([
      { id: 'ram', name: 'Ram Thapa', dates: ['2026-12-03', '2026-12-04'], pending: false },
      { id: 'gita', name: 'Gita Rai', dates: ['2026-12-04'], pending: true },
    ]);
    expect(c.dates).toEqual(['2026-12-03', '2026-12-04']);
  });

  it('keeps to the requester’s team when it is known', () => {
    const c = teamClash(DAYS, { requesterId: 'sita', from: '2026-12-03', to: '2026-12-05', inTeam: (id) => id !== 'ram' });
    expect(c.people.map((p) => p.id)).toEqual(['gita']);
    expect(c.dates).toEqual(['2026-12-04']);
  });

  it('finds nobody when only the requester is off', () => {
    expect(teamClash(DAYS, { requesterId: 'sita', from: '2026-12-05', to: '2026-12-05' })).toEqual({ people: [], dates: [] });
    expect(teamClash(null, { requesterId: 'sita', from: '2026-12-05', to: '2026-12-05' })).toEqual({ people: [], dates: [] });
  });
});

describe('clashSentence', () => {
  const two = { people: [{ id: 'a' }, { id: 'b' }], dates: ['2026-11-30'] };

  it('counts the others and says when', () => {
    expect(clashSentence(two, { team: 'your', today: TODAY })).toBe('2 others in your team are off on 14 Mangsir');
    expect(clashSentence({ people: [{ id: 'a' }], dates: ['2026-12-03', '2026-12-04'] }, { team: 'their', today: TODAY })).toBe(
      '1 other in their team is off on 17 and 18 Mangsir',
    );
  });

  it('gives a span when the others are off on more than two days, and leaves the team out when it is not known', () => {
    expect(
      clashSentence(
        { people: [{ id: 'a' }, { id: 'b' }, { id: 'c' }], dates: ['2026-12-03', '2026-12-04', '2026-12-06'] },
        { today: TODAY },
      ),
    ).toBe('3 others are off between 17 and 20 Mangsir');
  });

  it('says nothing when nobody else is off', () => {
    expect(clashSentence({ people: [], dates: [] })).toBeNull();
    expect(clashSentence(null)).toBeNull();
  });
});

describe('teamOf', () => {
  const nodes = [
    { id: 'sita', manager_id: 'm1', unit_name: 'Finance' },
    { id: 'ram', manager_id: 'm1', unit_name: 'Finance' },
    { id: 'gita', manager_id: 'm2', unit_name: 'Finance' },
    { id: 'ceo', manager_id: null, unit_name: 'Board' },
    { id: 'cfo', manager_id: null, unit_name: 'Board' },
    { id: 'loner', manager_id: null, unit_name: null },
  ];

  it('is the people with the same line manager', () => {
    const inTeam = teamOf(nodes, 'sita');
    expect(['sita', 'ram', 'gita', 'ceo'].map(inTeam)).toEqual([true, true, false, false]);
  });

  it('is the department for someone without a line manager', () => {
    const inTeam = teamOf(nodes, 'ceo');
    expect(['cfo', 'sita'].map(inTeam)).toEqual([true, false]);
  });

  it('is unknown for someone not in the chart or with nothing to go by', () => {
    expect(teamOf(nodes, 'nobody')).toBeNull();
    expect(teamOf(nodes, 'loner')).toBeNull();
    expect(teamOf(null, 'sita')).toBeNull();
  });
});
