import { describe, expect, it } from 'vitest';
import { eventText, holidayLines, QUICK_REQUESTS, quickRequests, waitingText } from './homeCards';

describe('self-service home cards (CH-25)', () => {
  it('offers the four quick requests, each opening its form, and only the pages the person can open', () => {
    expect(QUICK_REQUESTS.map((q) => q.label)).toEqual(['Leave request', 'Time request', 'Overtime request', 'Travel request']);
    expect(QUICK_REQUESTS.map((q) => q.to)).toEqual([
      '/me/leave?request=true',
      '/me/attendance?correct=1',
      '/me/attendance/overtime?request=true',
      '/me/claims/travel?request=true',
    ]);
    expect(quickRequests((p) => p !== '/me/claims/travel').map((q) => q.key)).toEqual(['leave', 'time', 'overtime']);
  });

  it('shows holidays in BS with AD', () => {
    const [h] = holidayLines([{ date: '2026-10-21', name: 'Dashain', optional: false }]);
    expect(h.bs).toMatch(/^\d{1,2} [A-Z][a-z]+ 208\d$/);
    expect(h.ad).toBe('21 Oct 2026');
    expect(holidayLines(null)).toEqual([]);
  });

  it('words team events and the requests waiting', () => {
    expect(eventText({ kind: 'birthday', daysAway: 0 })).toBe('Birthday today');
    expect(eventText({ kind: 'anniversary', daysAway: 3, years: 5 })).toBe('5 years at work in 3 days');
    expect(eventText({ kind: 'anniversary', daysAway: 1, years: 1 })).toBe('1 year at work tomorrow');
    expect(waitingText(0)).toBe('Nothing waits for your decision');
    expect(waitingText(2)).toBe('requests wait for your decision');
  });
});
