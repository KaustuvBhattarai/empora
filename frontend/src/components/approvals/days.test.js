import { describe, expect, it } from 'vitest';
import { calendarWeeks, datesLabel, offDay, offDayMap, requestDays, spanLabel, spanOf, weekEnd, weekStart, weekdayOf } from './days';

const TODAY = '2026-11-29'; // 13 Mangsir 2083

describe('requestDays', () => {
  it('reads the range of a leave request and the day of a one-day request', () => {
    expect(requestDays({ objectType: 'leave_request', summary: { from: '2026-12-03', to: '2026-12-06' } })).toEqual({
      from: '2026-12-03',
      to: '2026-12-06',
    });
    expect(requestDays({ objectType: 'ot_request', summary: { local_date: '2026-11-28' } })).toEqual({
      from: '2026-11-28',
      to: '2026-11-28',
    });
    expect(requestDays({ objectType: 'timesheet', summary: { weekStart: '2026-11-22', weekEnd: '2026-11-28' } })).toEqual({
      from: '2026-11-22',
      to: '2026-11-28',
    });
    // A punch removal (AT-24) waiting for a second HR user is about its day, as a manual punch is.
    expect(requestDays({ objectType: 'attendance_change_request', summary: { kind: 'void_punch', localDate: '2026-11-27' } })).toEqual({
      from: '2026-11-27',
      to: '2026-11-27',
    });
  });

  it('takes a leave without an end date as one day and puts a reversed range the right way round', () => {
    expect(requestDays({ objectType: 'leave_request', summary: { from: '2026-12-03' } })).toEqual({
      from: '2026-12-03',
      to: '2026-12-03',
    });
    expect(requestDays({ objectType: 'leave_request', summary: { from: '2026-12-06', to: '2026-12-03' } })).toEqual({
      from: '2026-12-03',
      to: '2026-12-06',
    });
  });

  it('has no days for requests that are not about days, or without a readable date', () => {
    expect(requestDays({ objectType: 'payroll_run', summary: { bs_year: 2083 } })).toBeNull();
    expect(requestDays({ objectType: 'attendance_change_request', summary: { kind: 'upload' } })).toBeNull();
    expect(requestDays({ objectType: 'leave_request', summary: { from: 'soon' } })).toBeNull();
    expect(requestDays({ objectType: 'leave_request' })).toBeNull();
    expect(requestDays(null)).toBeNull();
  });
});

describe('weeks', () => {
  it('starts a week on Sunday and ends it on Saturday', () => {
    expect(weekdayOf('2026-11-29')).toBe(0);
    expect(weekStart('2026-12-03')).toBe('2026-11-29');
    expect(weekEnd('2026-12-03')).toBe('2026-12-05');
    expect(weekStart('2026-11-29')).toBe('2026-11-29');
  });
});

describe('calendarWeeks', () => {
  it('draws the weeks a range touches, marking its days and its ends', () => {
    const { rows, label } = calendarWeeks('2026-12-03', '2026-12-06');
    expect(rows).toHaveLength(2);
    expect(rows[0].cells.map((c) => c.ad)).toEqual([
      '2026-11-29',
      '2026-11-30',
      '2026-12-01',
      '2026-12-02',
      '2026-12-03',
      '2026-12-04',
      '2026-12-05',
    ]);
    expect(rows[0].cells.map((c) => c.day)).toEqual([13, 14, 15, 16, 17, 18, 19]);
    expect(rows[0].cells.filter((c) => c.inRange).map((c) => c.day)).toEqual([17, 18, 19]);
    expect(rows[0].cells[4]).toMatchObject({ first: true, last: false, weekday: 4 });
    expect(rows[1].cells[0]).toMatchObject({ ad: '2026-12-06', inRange: true, first: false, last: true });
    expect(rows[1].cells[1].inRange).toBe(false);
    expect(label).toBe('Mangsir 2083');
  });

  it('names both months when the drawn weeks cross into the next', () => {
    expect(calendarWeeks('2026-12-14', '2026-12-16').label).toBe('Mangsir – Poush 2083');
    expect(calendarWeeks('2027-04-13', '2027-04-14').label).toBe('Chaitra 2083 – Baishakh 2084');
  });

  it('marks a one-day request as both first and last', () => {
    const { rows } = calendarWeeks('2026-11-28', '2026-11-28');
    expect(rows).toHaveLength(1);
    expect(rows[0].cells[6]).toMatchObject({ ad: '2026-11-28', first: true, last: true, inRange: true });
  });

  it('keeps the first two and last two weeks of a long range and counts the weeks between', () => {
    const { rows } = calendarWeeks('2026-12-01', '2027-03-01');
    expect(rows).toHaveLength(5);
    expect(rows[2]).toEqual({ gap: 10 });
    expect(rows[0].cells[2]).toMatchObject({ ad: '2026-12-01', first: true });
    expect(rows[4].cells[1]).toMatchObject({ ad: '2027-03-01', last: true });
  });

  it('draws nothing without a range', () => {
    expect(calendarWeeks(null, null)).toEqual({ rows: [], label: '' });
  });
});

describe('days off', () => {
  const map = offDayMap([
    { date: '2026-12-05', weeklyOff: true, holidays: [] },
    { date: '2026-12-15', weeklyOff: false, holidays: [{ name_en: 'Udhauli Parva', applies: true, optional: false }] },
    { date: '2026-12-16', weeklyOff: false, holidays: [{ name_en: 'Tamu Lhosar', applies: false, optional: true }] },
  ]);

  it('takes weekly offs and holidays that apply to everyone from the calendar', () => {
    expect(offDay('2026-12-05', map)).toEqual({ off: true, holiday: null });
    expect(offDay('2026-12-15', map)).toEqual({ off: true, holiday: 'Udhauli Parva' });
  });

  it('keeps an optional holiday a working day', () => {
    expect(offDay('2026-12-16', map)).toEqual({ off: false, holiday: null });
  });

  it('falls back to Saturday for a date the calendar does not cover', () => {
    expect(offDay('2026-12-12', map)).toEqual({ off: true, holiday: null });
    expect(offDay('2026-12-11', map)).toEqual({ off: false, holiday: null });
    expect(offDay('2026-12-12', null)).toEqual({ off: true, holiday: null });
  });
});

describe('spanOf', () => {
  it('covers every range from the first Sunday to the last Saturday', () => {
    expect(spanOf([{ from: '2026-12-03', to: '2026-12-06' }, null, { from: '2026-11-27', to: '2026-11-27' }])).toEqual({
      from: '2026-11-22',
      to: '2026-12-12',
    });
  });

  it('can leave the ends as they are, and keeps within the most days the server takes', () => {
    expect(spanOf([{ from: '2026-12-03', to: '2026-12-06' }], { pad: false })).toEqual({ from: '2026-12-03', to: '2026-12-06' });
    expect(spanOf([{ from: '2026-01-01', to: '2028-01-01' }], { pad: false, maxDays: 10 })).toEqual({
      from: '2026-01-01',
      to: '2026-01-10',
    });
  });

  it('is null without ranges', () => {
    expect(spanOf([])).toBeNull();
    expect(spanOf([null])).toBeNull();
  });
});

describe('datesLabel', () => {
  it('says one date, two dates and a span in Bikram Sambat, without this year', () => {
    expect(datesLabel(['2026-11-30'], { today: TODAY })).toBe('14 Mangsir');
    expect(datesLabel(['2026-12-03', '2026-12-04'], { today: TODAY })).toBe('17 and 18 Mangsir');
    expect(datesLabel(['2026-12-03', '2026-12-04', '2026-12-06'], { today: TODAY })).toBe('17 to 20 Mangsir');
    expect(datesLabel(['2026-12-03', '2026-12-04', '2026-12-06'], { spanWord: 'and', today: TODAY })).toBe('17 and 20 Mangsir');
  });

  it('names both months across a month end, and a year that is not this one', () => {
    expect(datesLabel(['2026-12-15', '2026-12-16'], { today: TODAY })).toBe('29 Mangsir and 1 Poush');
    expect(datesLabel(['2027-04-14'], { today: TODAY })).toBe('1 Baishakh 2084');
  });

  it('is empty without dates', () => {
    expect(datesLabel([], { today: TODAY })).toBe('');
  });
});

describe('spanLabel', () => {
  it('says a span with the month once when it stays in one month', () => {
    expect(spanLabel('2026-12-03', '2026-12-06', { today: TODAY })).toBe('17 to 20 Mangsir');
    expect(spanLabel('2026-12-14', '2026-12-16', { today: TODAY })).toBe('28 Mangsir to 1 Poush');
  });

  it('says one day once', () => {
    expect(spanLabel('2026-11-30', '2026-11-30', { today: TODAY })).toBe('14 Mangsir');
    expect(spanLabel('2026-11-30', undefined, { today: TODAY })).toBe('14 Mangsir');
    expect(spanLabel('', '', { today: TODAY })).toBe('');
  });

  it('gives the year of a span outside this year', () => {
    expect(spanLabel('2027-04-13', '2027-04-14', { today: TODAY })).toBe('30 Chaitra to 1 Baishakh 2084');
  });
});
