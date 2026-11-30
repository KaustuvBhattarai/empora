import { describe, expect, it } from 'vitest';
import { cleanSections, CV_DEFAULT, CV_SECTIONS, loadSections, saveSections, snapshotUrl } from './cvSnapshot';

function memory() {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)) };
}

describe('CV snapshot', () => {
  it('has Rigo’s fifteen sections and ticks the first four', () => {
    expect(CV_SECTIONS).toHaveLength(15);
    expect(CV_DEFAULT).toEqual(CV_SECTIONS.slice(0, 4).map((s) => s.value));
  });

  it('keeps known sections in Rigo order', () => {
    expect(cleanSections(['awards', 'personal', 'nope'])).toEqual(['personal', 'awards']);
    expect(cleanSections([])).toEqual(CV_DEFAULT);
    expect(cleanSections(null)).toEqual(CV_DEFAULT);
  });

  it('remembers the choice for the next person', () => {
    const s = memory();
    expect(loadSections(s)).toEqual(CV_DEFAULT);
    saveSections(['trainings', 'job'], s);
    expect(loadSections(s)).toEqual(['job', 'trainings']);
  });

  it('survives storage that throws', () => {
    const broken = {
      getItem: () => {
        throw new Error('blocked');
      },
      setItem: () => {
        throw new Error('blocked');
      },
    };
    expect(loadSections(broken)).toEqual(CV_DEFAULT);
    expect(() => saveSections(['job'], broken)).not.toThrow();
  });

  it('builds the page address', () => {
    expect(snapshotUrl('e1', ['job', 'personal'])).toBe('/api/v1/employees/e1/snapshot?sections=personal%2Cjob');
  });
});
