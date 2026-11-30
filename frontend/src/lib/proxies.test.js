import { describe, expect, it } from 'vitest';
import { removable, scopeWords } from './proxies';

describe('scopeWords', () => {
  it('names what a proxy may file in a sentence', () => {
    expect(scopeWords(['leave'])).toBe('Leave');
    expect(scopeWords(['attendance', 'leave'])).toBe('Leave and attendance corrections');
    expect(scopeWords(['leave', 'attendance', 'overtime'])).toBe('Leave, attendance corrections and overtime');
    expect(scopeWords([])).toBe('—');
  });
});

describe('removable', () => {
  it('lets HR remove a proxy that gives access now or later', () => {
    expect(['current', 'upcoming', 'ended', 'removed'].map((state) => removable({ state }))).toEqual([true, true, false, false]);
  });
});
