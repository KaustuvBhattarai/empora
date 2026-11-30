import { describe, expect, it } from 'vitest';
import { EVENT_TABS, eventsIn, sideLines } from './eventsHistory';

const events = [
  { id: 1, category: 'transfer', changes: [{ label: 'Branch', before: 'Head Office', after: 'Pokhara' }] },
  { id: 2, category: 'position', changes: [{ label: 'Designation', before: null, after: 'Officer' }] },
  { id: 3, category: null, changes: [] },
];

describe('events and history (CH-6)', () => {
  it("has Rigo's four tabs and filters by category", () => {
    expect(EVENT_TABS.map((t) => t.label)).toEqual(['Everything', 'Transfer', 'Position change', 'Pay change']);
    expect(eventsIn(events, 'all')).toHaveLength(3);
    expect(eventsIn(events, 'transfer').map((e) => e.id)).toEqual([1]);
    expect(eventsIn(events, 'pay')).toEqual([]);
    expect(eventsIn(undefined, 'all')).toEqual([]);
  });

  it('writes each side of the change', () => {
    expect(sideLines(events[0].changes, 'before')).toEqual(['Branch: Head Office']);
    expect(sideLines(events[1].changes, 'before')).toEqual(['Designation: —']);
    expect(sideLines(events[1].changes, 'after')).toEqual(['Designation: Officer']);
  });
});
