import { describe, expect, it } from 'vitest';
import { days, errorLines, goLiveMonth, goLiveText, importLabel, MONTH_OPTIONS, openingState } from './leaveOpenings';

describe('the go-live month', () => {
  it('is a BS year and month', () => {
    expect(goLiveMonth(2083, 9)).toBe('2083-09');
    expect(goLiveMonth('2083', '12')).toBe('2083-12');
    expect(goLiveMonth(2083, 13)).toBeNull();
    expect(goLiveMonth('', 9)).toBeNull();
  });
  it('reads as a month name', () => {
    expect(goLiveText('2083-09')).toBe('Poush 2083');
    expect(goLiveText('2083-04')).toBe('Shrawan 2083');
    expect(goLiveText(null)).toBe('—');
    expect(MONTH_OPTIONS).toHaveLength(12);
  });
});

describe('the import', () => {
  it('names the rows it will post, and not while there are errors', () => {
    expect(importLabel(null)).toBe('Import');
    expect(importLabel({ rows: [1, 2, 3], errors: [] })).toBe('Import 3 rows');
    expect(importLabel({ rows: [1], errors: [] })).toBe('Import 1 row');
    expect(importLabel({ rows: [1], errors: [{ row: 2, message: 'x' }] })).toBe('Import');
    expect(errorLines([{ row: 4, message: 'no employee with code E9' }])).toEqual(['Row 4: no employee with code E9']);
  });
  it('shows each row as imported or locked', () => {
    expect(openingState('locked').label).toBe('Locked');
    expect(openingState('imported')).toEqual({ tone: 'success', label: 'Imported' });
    expect(days('4.500')).toBe('4.5');
    expect(days(null)).toBe('0');
  });
});
