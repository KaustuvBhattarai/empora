import { describe, expect, it } from 'vitest';
import {
  checkLines,
  clockText,
  initiatedLabel,
  lineClock,
  linesPayload,
  linesText,
  newLine,
  nextLine,
  recordedText,
  requestRows,
  stepText,
} from './timeRequests';

const line = (over) => ({ ...newLine('2026-11-25'), ...over });

describe('checkLines', () => {
  it('accepts a check-in and a check-out with their notes', () => {
    expect(checkLines([line({ inTime: '09:20', inNote: 'forgot', outTime: '17:40', outNote: 'forgot' })]).ok).toBe(true);
  });

  it('asks for a time, HH:MM, a check-out after the check-in and a note for each time', () => {
    const a = line({});
    const b = line({ localDate: '2026-11-26', inTime: '9.20' });
    const c = line({ localDate: '2026-11-27', inTime: '18:00', inNote: 'x', outTime: '06:00', outNote: 'y' });
    const d = line({ localDate: '2026-11-28', outTime: '17:00' });
    const { ok, errors } = checkLines([a, b, c, d]);
    expect(ok).toBe(false);
    expect(errors[a.key].inTime).toBe('Give a check-in or a check-out time');
    expect(errors[b.key].inTime).toMatch(/HH:MM/);
    expect(errors[c.key].outTime).toMatch(/switch on Next day/);
    expect(errors[d.key]).toEqual({ outNote: 'Give a note' });
  });

  it('lets a night shift end the next morning, and notes wait for a reason when one is given', () => {
    const c = line({ inTime: '18:00', outTime: '06:00', outNextDay: true });
    expect(checkLines([c], { needNotes: false }).ok).toBe(true);
    expect(checkLines([c]).errors[c.key]).toEqual({ inNote: 'Give a note', outNote: 'Give a note' });
  });

  it('refuses the same day twice', () => {
    const a = line({ inTime: '09:00', inNote: 'x' });
    const b = line({ outTime: '18:00', outNote: 'y' });
    expect(checkLines([a, b]).errors[b.key].localDate).toBe('This day is already in the request');
  });
});

describe('nextLine and linesPayload', () => {
  it('adds the day after the last one, never a day still to come', () => {
    expect(nextLine([line({ localDate: '2026-11-25' }), line({ localDate: '2026-11-27' })], '2026-11-30').localDate).toBe('2026-11-28');
    expect(nextLine([line({ localDate: '2026-11-30' })], '2026-11-30')).toBeNull();
    expect(nextLine([], '2026-11-30').localDate).toBe('2026-11-30');
  });

  it('sends the days in order, blank times as null and a note only with its time', () => {
    const p = linesPayload([
      line({ localDate: '2026-11-26', inTime: ' 09:00 ', inNote: ' late bus ', outNote: 'stray' }),
      line({ inTime: '18:00', outTime: '06:00', outNextDay: true, inNote: 'a', outNote: 'b' }),
    ]);
    expect(p).toEqual([
      { localDate: '2026-11-25', inTime: '18:00', outTime: '06:00', outNextDay: true, inNote: 'a', outNote: 'b' },
      { localDate: '2026-11-26', inTime: '09:00', outTime: null, outNextDay: false, inNote: 'late bus', outNote: null },
    ]);
  });
});

describe('clock and recorded text', () => {
  it('reads instants in Nepal time and marks a next-day check-out', () => {
    expect(clockText('2026-11-25T03:27:00Z')).toBe('09:12');
    expect(clockText('2026-11-26T00:15:00Z', true)).toBe('06:00 (next day)');
    expect(clockText(null)).toBe('');
    expect(lineClock({ out_time: '2026-11-26T00:15:00Z', out_next_day: true }, 'out')).toBe('06:00 (next day)');
  });

  it('says what the device recorded, and what is missing', () => {
    const p = (at, direction, sourceLabel = 'terminal') => ({ at, direction, sourceLabel });
    expect(recordedText({ punches: [p('2026-11-25T03:27:00Z', 'in')] })).toBe('09:12 in (terminal), no check-out');
    expect(recordedText({ punches: [p('2026-11-25T12:15:00Z', 'out', 'web')] })).toBe('no check-in, 18:00 out (web)');
    expect(recordedText({ punches: [] })).toBe('nothing recorded');
    // A terminal that does not say in or out: the day's record still knows the first in.
    expect(recordedText({ firstIn: '2026-11-25T03:27:00Z', punches: [p('2026-11-25T03:27:00Z', 'unknown')] })).toBe(
      '09:12 (terminal), no check-out',
    );
  });
});

describe('list helpers', () => {
  it('lists each day of a request apart, and other corrections once', () => {
    const rows = requestRows([
      { id: 'a', local_date: '2026-11-25', lines: [{ local_date: '2026-11-25' }, { local_date: '2026-11-26' }] },
      { id: 'b', local_date: '2026-11-24', lines: [] },
    ]);
    expect(rows.map((r) => [r.rowKey, r.forDate])).toEqual([
      ['a:0', '2026-11-25'],
      ['a:1', '2026-11-26'],
      ['b:0', '2026-11-24'],
    ]);
  });

  it("sums up a request's days", () => {
    expect(linesText([{ in_time: '2026-11-25T03:35:00Z', out_time: '2026-11-25T11:55:00Z' }])).toBe('check-in 09:20, check-out 17:40');
    expect(linesText([{ out_time: '2026-11-26T00:15:00Z', out_next_day: true }])).toBe('check-out 06:00 (next day)');
    expect(linesText([{}, {}, {}])).toBe('3 days');
  });

  it('names who initiated it and the level reached', () => {
    expect([initiatedLabel('self'), initiatedLabel('manager'), initiatedLabel('admin'), initiatedLabel(null)]).toEqual([
      'Self',
      'Manager',
      'Admin',
      '-',
    ]);
    expect(stepText({ status: 'pending', step: 1, total_steps: 2 })).toBe('Step 2 of 2');
    expect(stepText({ status: 'pending', step: 0, total_steps: 1 })).toBe('');
    expect(stepText({ status: 'approved', step: 2, total_steps: 2 })).toBe('');
  });
});
