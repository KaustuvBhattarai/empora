import { describe, expect, it } from 'vitest';
import { categoryOfKind, EVENT_CATEGORIES, EVENT_TABS, eventsIn, kindsIn, sideLines } from './eventsHistory';

const events = [
  { id: 1, category: 'transfer', changes: [{ label: 'Branch', before: 'Head Office', after: 'Pokhara' }] },
  { id: 2, category: 'position', changes: [{ label: 'Designation', before: null, after: 'Officer' }] },
  { id: 3, category: null, changes: [] },
  { id: 4, category: 'assignment', changes: [{ label: 'Branch', before: null, after: 'Pokhara' }] },
];

describe('events and history (CH-6)', () => {
  it("has Rigo's tabs, with Assignment, and filters by category", () => {
    expect(EVENT_TABS.map((t) => t.label)).toEqual(['Everything', 'Transfer', 'Position change', 'Pay change', 'Assignment']);
    expect(eventsIn(events, 'all')).toHaveLength(4);
    expect(eventsIn(events, 'transfer').map((e) => e.id)).toEqual([1]);
    expect(eventsIn(events, 'assignment').map((e) => e.id)).toEqual([4]);
    expect(eventsIn(events, 'pay')).toEqual([]);
    expect(eventsIn(undefined, 'all')).toEqual([]);
  });

  it('writes each side of the change', () => {
    expect(sideLines(events[0].changes, 'before')).toEqual(['Branch: Head Office']);
    expect(sideLines(events[1].changes, 'before')).toEqual(['Designation: —']);
    expect(sideLines(events[1].changes, 'after')).toEqual(['Designation: Officer']);
  });

  it('offers the event inside its category when recording', () => {
    const kinds = ['promotion', 'transfer', 'salary_revision', 'note', 'separation'].map((value) => ({ value }));
    expect(EVENT_CATEGORIES.map((c) => c.label)).toEqual(['Position change', 'Transfer', 'Pay change', 'Other']);
    expect(kindsIn('transfer', kinds).map((k) => k.value)).toEqual(['transfer']);
    expect(kindsIn('other', kinds).map((k) => k.value)).toEqual(['note', 'separation']);
    expect(kindsIn('nothing', kinds)).toEqual([]);
    expect(categoryOfKind('manager_change')).toBe('transfer');
    expect(categoryOfKind('rehire')).toBe('other');
  });

  it("files Rigo's level, title, status, unit and location events under its categories (AD-13)", () => {
    expect(['level_change', 'functional_title_change', 'status_change'].map(categoryOfKind)).toEqual(['position', 'position', 'position']);
    expect(['unit_transfer', 'location_transfer'].map(categoryOfKind)).toEqual(['transfer', 'transfer']);
  });
});
