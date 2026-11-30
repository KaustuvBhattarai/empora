import { describe, expect, it } from 'vitest';
import { addsUp, dayOptions, donutParts, pendingLink, tileLink, whereTone } from './leaveTime';

const d = {
  headcount: 10,
  notCalculated: 1,
  tiles: [
    { key: 'atWork', label: 'At Work', value: 5, view: 'in' },
    { key: 'onLeave', label: 'On Leave', value: 1, view: 'leave' },
    { key: 'absent', label: 'Absent', value: 1, view: 'absent' },
    { key: 'onTravel', label: 'On Travel', value: 1, view: 'travel' },
    { key: 'onHoliday', label: 'On Holiday', value: 1, view: null },
  ],
};

describe('leave and time dashboard', () => {
  it('names the three days', () => {
    expect(dayOptions(['2026-11-30', '2026-11-29', '2026-11-28']).map((o) => o.label)).toEqual(['Today', 'Yesterday', 'Day before']);
  });

  it('opens the Today page for the day and the tile', () => {
    expect(tileLink(d.tiles[3], '2026-11-29')).toBe('/attendance?date=2026-11-29&filter=travel');
    expect(tileLink(d.tiles[4], '2026-11-29')).toBe('/attendance?date=2026-11-29');
    expect(pendingLink({ kinds: ['regularisation_request', 'attendance_change_request'] })).toBe('/approvals?kind=regularisation_request');
  });

  it('makes the donut of the tiles and the rest', () => {
    expect(donutParts(d).map((p) => p.count)).toEqual([5, 1, 1, 1, 1, 1]);
    expect(addsUp(d)).toBe(true);
    expect(addsUp({ ...d, headcount: 11 })).toBe(false);
  });

  it('dots each kind of day', () => {
    expect(whereTone('work')).toBe('success');
    expect(whereTone('weekly_off')).toBe('neutral');
    expect(whereTone('other')).toBe('neutral');
  });
});
