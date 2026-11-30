import { describe, expect, it } from 'vitest';
import { leaverClasses, splitText } from './attrition';

describe('attrition split', () => {
  it('shows not recorded and other only when someone falls in them', () => {
    const keys = (s) => leaverClasses(s).map((k) => k.key);
    expect(keys(null)).toEqual([]);
    expect(keys({ voluntary: 2, involuntary: 1, other: 0, notRecorded: 0 })).toEqual(['voluntary', 'involuntary']);
    expect(keys({ voluntary: 0, involuntary: 0, other: 1, notRecorded: 3 })).toEqual(['voluntary', 'involuntary', 'other', 'notRecorded']);
    expect(splitText({ voluntary: 2, involuntary: 1, other: 0, notRecorded: 1 })).toBe('2 voluntary, 1 involuntary, 1 not recorded');
    expect(splitText(null)).toBe('');
  });
});
