import { describe, expect, it } from 'vitest';
import { cutoffText, overtimeLabel, requestDates } from './runLists';

const fmt = (d) => `<${d.slice(0, 10)}>`;

describe('pay run lists helpers', () => {
  it('writes the cut-off line', () => {
    expect(
      cutoffText(
        {
          attendanceLockedAt: '2026-09-17T05:00:00Z',
          attendanceLockedBy: 'Asha',
          lastDeviceSync: null,
          daysProcessed: 58,
          daysExpected: 62,
        },
        fmt,
      ),
    ).toBe('Attendance locked <2026-09-17> by Asha; no device sync yet; 58 of 62 days processed');
    expect(cutoffText({ attendanceLockedAt: null, lastDeviceSync: '2026-09-16T01:00:00Z', daysProcessed: 0, daysExpected: 0 }, fmt)).toBe(
      'Attendance not locked yet; last device sync <2026-09-16>; 0 of 0 days processed',
    );
  });

  it('labels overtime states and request dates', () => {
    expect(overtimeLabel('to_pay', { hours: '2.00' })).toBe('To be paid · 2.00 h');
    expect(overtimeLabel('waiting')).toBe('Waiting approval');
    expect(requestDates({ from: '2026-09-01', until: '2026-09-01' }, fmt)).toBe('<2026-09-01>');
    expect(requestDates({ from: '2026-09-01', until: '2026-09-02' }, fmt)).toBe('<2026-09-01> to <2026-09-02>');
  });
});
