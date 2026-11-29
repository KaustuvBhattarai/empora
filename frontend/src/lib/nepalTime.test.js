import { afterEach, describe, expect, it, vi } from 'vitest';
import { fmtTime, nptDateOf, nptInstant, nptIso, splitNpt, todayNpt } from './format';

/**
 * Times are shown in Nepal time whatever zone the device is set to (UX-018): a manager travelling in India or a laptop
 * left on UTC sees the same clock as the office.
 */
const ZONES = ['UTC', 'Asia/Kolkata', 'Asia/Kathmandu', 'America/New_York'];
const original = process.env.TZ;

describe.each(ZONES)('Nepal time on a device set to %s', (zone) => {
  afterEach(() => {
    process.env.TZ = original;
    vi.useRealTimers();
  });

  it('shows the Nepal clock and date of an instant', () => {
    process.env.TZ = zone;
    expect(new Date('2026-11-29T00:00:00Z').getTimezoneOffset()).toBe(
      { UTC: 0, 'Asia/Kolkata': -330, 'Asia/Kathmandu': -345, 'America/New_York': 300 }[zone],
    );
    expect(fmtTime('2026-11-29T12:00:00Z')).toBe('17:45');
    expect(fmtTime(new Date('2026-11-29T18:14:00Z'))).toBe('23:59');
    expect(nptDateOf('2026-11-29T18:15:00Z')).toBe('2026-11-30');
    expect(nptDateOf('2026-11-29T18:14:59Z')).toBe('2026-11-29');
    expect(splitNpt('2026-11-29T04:15:00Z')).toEqual({ date: '2026-11-29', time: '10:00' });
    expect(nptIso(Date.parse('2026-11-29T04:15:00Z'))).toBe('2026-11-29T10:00:00.000Z');
  });

  it("knows today's date in Nepal across the device's midnight", () => {
    process.env.TZ = zone;
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-11-29T18:20:00Z')); // 00:05 on the 30th in Nepal
    expect(todayNpt()).toBe('2026-11-30');
  });

  it('sends a Nepal date and time as an instant with its offset', () => {
    process.env.TZ = zone;
    const at = nptInstant('2026-11-30', '00:05');
    expect(at).toBe('2026-11-30T00:05:00+05:45');
    expect(new Date(at).toISOString()).toBe('2026-11-29T18:20:00.000Z');
  });
});

describe('Nepal time helpers with nothing to show', () => {
  it('answer null or a dash', () => {
    expect(nptDateOf(null)).toBeNull();
    expect(nptDateOf('not a date')).toBeNull();
    expect(splitNpt(undefined)).toBeNull();
    expect(fmtTime(null)).toBe('—');
  });
});
