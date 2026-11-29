import { describe, expect, it } from 'vitest';
import { compactCount, dayParts, leaveLanes, pairSpans, rateWeek, ringParts, rowSpans, sparkGeometry, workingWeek } from './figures';

const tiles = (o) => Object.entries(o).map(([key, value]) => ({ key, value }));

describe('the parts of the day', () => {
  it('splits the headcount into parts that never overlap', () => {
    const p = dayParts({
      tiles: tiles({ headcount: 52, present: 40, late: 3, absent: 2, pendingApprovals: 9, exceptions: 4 }),
      daily: [
        { date: '2026-11-28', onLeave: 1 },
        { date: '2026-11-29', onLeave: 4 },
      ],
      today: '2026-11-29',
      notIn: 5,
    });
    expect(p).toEqual({ headcount: 52, present: 40, onTime: 37, late: 3, absent: 2, onLeave: 4, notIn: 5 });
    expect(p.onTime + p.late + p.absent + p.onLeave).toBeLessThanOrEqual(p.headcount);
  });

  it('reads an older server without the daily figures as no one on leave', () => {
    const p = dayParts({ tiles: tiles({ headcount: 10, present: 0, late: 0, absent: 0 }), today: '2026-11-29', notIn: 10 });
    expect(p.onLeave).toBe(0);
    expect(p.notIn).toBe(10);
  });

  it('never counts more late than in', () => {
    const p = dayParts({ tiles: tiles({ headcount: 5, present: 1, late: 2, absent: 0 }), today: '2026-11-29' });
    expect([p.onTime, p.late]).toEqual([0, 1]);
  });
});

describe('the week behind a trend line', () => {
  const daily = [
    { date: '2026-11-20', late: 9, scheduled: 50 },
    { date: '2026-11-21', late: 0, scheduled: 0 }, // a Saturday: nobody scheduled
    { date: '2026-11-22', late: 2, scheduled: 50 },
    { date: '2026-11-23', late: 1, scheduled: 50 },
    { date: '2026-11-24', late: 4, scheduled: 50 },
    { date: '2026-11-25', late: 0, scheduled: 50 },
    { date: '2026-11-26', late: 3, scheduled: 50 },
    { date: '2026-11-27', late: 2, scheduled: 50 },
    { date: '2026-11-28', late: 0, scheduled: 0 },
    { date: '2026-11-29', late: 3, scheduled: 48 },
  ];

  it('takes the last seven working days up to today', () => {
    expect(workingWeek(daily, '2026-11-29', 'late').map((p) => p.value)).toEqual([2, 1, 4, 0, 3, 2, 3]);
    expect(workingWeek(daily, '2026-11-29', 'late').at(-1).date).toBe('2026-11-29');
  });

  it('is empty without figures', () => {
    expect(workingWeek(undefined, '2026-11-29', 'late')).toEqual([]);
  });

  it('leaves today and days without a rate out of the attendance rate', () => {
    const trend = [
      { date: '2026-11-26', presentPct: 80 },
      { date: '2026-11-27', presentPct: null },
      { date: '2026-11-28', presentPct: 90 },
      { date: '2026-11-29', presentPct: 20 },
    ];
    expect(rateWeek(trend, '2026-11-29')).toEqual({
      points: [
        { date: '2026-11-26', value: 80 },
        { date: '2026-11-28', value: 90 },
      ],
      average: 85,
    });
    expect(rateWeek([], '2026-11-29')).toEqual({ points: [], average: null });
  });
});

describe('the sparkline', () => {
  it('runs from the first value to the last across the box', () => {
    const g = sparkGeometry([0, 2, 4], { width: 106, height: 26, pad: 3 });
    expect(g.d).toBe('M3,23 L53,13 L103,3');
    expect(g.last).toEqual({ x: 103, y: 3 });
  });

  it('starts counts at zero and lets a rate use its own range', () => {
    expect(sparkGeometry([2, 2], { width: 20, height: 10, pad: 0 }).d).toBe('M0,0 L20,0');
    expect(sparkGeometry([80, 90], { width: 20, height: 10, pad: 0, zero: false }).d).toBe('M0,10 L20,0');
  });

  it('draws a flat line for equal values and nothing for one value', () => {
    expect(sparkGeometry([0, 0, 0], { width: 20, height: 10, pad: 0 }).d).toBe('M0,10 L10,10 L20,10');
    expect(sparkGeometry([5], { width: 20, height: 10 })).toBeNull();
  });
});

describe('the spans of a row of tiles', () => {
  it('keeps every row full', () => {
    expect(rowSpans(1)).toEqual([12]);
    expect(rowSpans(2)).toEqual([6, 6]);
    expect(rowSpans(3)).toEqual([4, 4, 4]);
    expect(rowSpans(4)).toEqual([3, 3, 3, 3]);
    expect(rowSpans(5)).toEqual([4, 4, 4, 6, 6]);
    expect(rowSpans(7)).toEqual([3, 3, 3, 3, 4, 4, 4]);
    expect(rowSpans(0)).toEqual([]);
    for (let n = 1; n <= 12; n += 1) expect(rowSpans(n).reduce((a, b) => a + b, 0) % 12).toBe(0);
  });

  it('gives an odd last tile the whole row on two columns', () => {
    expect(pairSpans(3)).toEqual([1, 1, 2]);
    expect(pairSpans(1)).toEqual([2]);
    expect(pairSpans(4)).toEqual([1, 1, 1, 1]);
  });
});

describe('who is off', () => {
  const off = (employeeId, nameEn, extra = {}) => ({ employeeId, nameEn, type: 'ANNUAL', status: 'approved', halfDay: false, ...extra });

  it('joins a person’s days into bars, one lane each, earliest first', () => {
    const days = [
      { date: '2026-11-30', off: [off('b', 'Ram Thapa')] },
      { date: '2026-12-01', off: [off('b', 'Ram Thapa'), off('a', 'Sita Karki', { halfDay: true })] },
      { date: '2026-12-02', off: [off('b', 'Ram Thapa')] },
      { date: '2026-12-04', off: [off('b', 'Ram Thapa', { status: 'pending' })] },
      { date: '2026-12-20', off: [off('c', 'Out of range')] },
    ];
    expect(leaveLanes(days, '2026-11-29')).toEqual([
      {
        employeeId: 'b',
        name: 'Ram Thapa',
        bars: [
          { start: 1, end: 3, from: '2026-11-30', to: '2026-12-02', type: 'ANNUAL', status: 'approved', halfDay: false },
          { start: 5, end: 5, from: '2026-12-04', to: '2026-12-04', type: 'ANNUAL', status: 'pending', halfDay: false },
        ],
      },
      {
        employeeId: 'a',
        name: 'Sita Karki',
        bars: [{ start: 2, end: 2, from: '2026-12-01', to: '2026-12-01', type: 'ANNUAL', status: 'approved', halfDay: true }],
      },
    ]);
  });

  it('keeps a second request on the same day out of the drawing', () => {
    const days = [{ date: '2026-11-29', off: [off('a', 'Sita'), off('a', 'Sita', { type: 'SICK' })] }];
    expect(leaveLanes(days, '2026-11-29')[0].bars).toHaveLength(1);
    expect(leaveLanes([], '2026-11-29')).toEqual([]);
  });
});

describe('compact counts', () => {
  it('writes a count up to 9,999 in full and shortens a larger one to three figures', () => {
    expect([0, 7, 1284, 9999].map(compactCount)).toEqual(['0', '7', '1,284', '9,999']);
    expect([12940, 128400, 1284000, 999950].map(compactCount)).toEqual(['12.9K', '128K', '1.28M', '1M']);
  });

  it('rounds a fraction mid-count and reads nothing as zero', () => {
    expect([12.6, null, undefined, 'x'].map(compactCount)).toEqual(['13', '0', '0', '0']);
  });
});

describe('the parts of a ring', () => {
  it('draws a part of one person at least as large as the smallest visible arc, and leaves zeros and large parts be', () => {
    const parts = ringParts(
      [
        { key: 'onTime', value: 40 },
        { key: 'late', value: 1 },
        { key: 'absent', value: 0 },
      ],
      52,
      0.05,
    );
    expect(parts.map((p) => p.value)).toEqual([40, 2.6, 0]);
    expect(parts[1].key).toBe('late');
  });

  it('measures the smallest arc against the parts when they outgrow the total', () => {
    expect(ringParts([{ value: 9 }, { value: 1 }], 4, 0.2).map((p) => p.value)).toEqual([9, 2]);
  });
});
