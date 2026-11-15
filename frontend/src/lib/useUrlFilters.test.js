import { describe, expect, it } from 'vitest';
import { patchParams, readFilters, withFilters } from './useUrlFilters';

const defaults = { filter: 'all', q: '', mine: false, page: 1, kinds: [] };

describe('readFilters', () => {
  it('uses the defaults when the query is empty', () => {
    expect(readFilters(new URLSearchParams(''), defaults)).toEqual(defaults);
  });

  it('reads each filter with the type of its default', () => {
    const p = new URLSearchParams('filter=late&q=ram&mine=true&page=3&kinds=leave,ot');
    expect(readFilters(p, defaults)).toEqual({ filter: 'late', q: 'ram', mine: true, page: 3, kinds: ['leave', 'ot'] });
  });

  it('falls back to the default for an unreadable number', () => {
    expect(readFilters(new URLSearchParams('page=abc'), defaults).page).toBe(1);
  });
});

describe('patchParams', () => {
  it('sets changed filters and drops the ones back at their default', () => {
    const start = new URLSearchParams('filter=late&q=ram&month=2083-07');
    const next = patchParams(start, { filter: 'all', q: 'sita' }, defaults);
    expect(next.toString()).toBe('q=sita&month=2083-07');
  });

  it('removes empty values and joins lists', () => {
    const next = patchParams(new URLSearchParams('q=ram'), { q: '', kinds: ['leave', 'ot'] }, defaults);
    expect(next.toString()).toBe('kinds=leave%2Cot');
  });

  it('does not change the params it was given', () => {
    const start = new URLSearchParams('filter=late');
    patchParams(start, { filter: 'absent' }, defaults);
    expect(start.toString()).toBe('filter=late');
  });
});

describe('withFilters', () => {
  it('builds a link with only the non-empty filters', () => {
    expect(withFilters('/attendance', { filter: 'late', q: '', kinds: [] })).toBe('/attendance?filter=late');
    expect(withFilters('/approvals', {})).toBe('/approvals');
  });
});
