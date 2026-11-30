import { describe, expect, it } from 'vitest';
import { REMOTE_AREA_CLASSES, remoteAreaName } from './remoteArea';

describe('remote area classes', () => {
  it('offers all five classes with RigoHR names', () => {
    expect(REMOTE_AREA_CLASSES.map((c) => c.value)).toEqual(['A', 'B', 'C', 'D', 'E']);
    expect(REMOTE_AREA_CLASSES[4].label).toBe('E (Nga)');
  });

  it('names a class, or none', () => {
    expect(remoteAreaName('A')).toBe('Class A (Ka)');
    expect(remoteAreaName(null)).toBe('None');
  });
});
