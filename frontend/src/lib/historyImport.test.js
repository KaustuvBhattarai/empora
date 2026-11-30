import { describe, expect, it } from 'vitest';
import { historyOptions, historyRows } from './historyImport';

describe('attendance history import', () => {
  it('sends only a BS year and month that make sense', () => {
    expect(historyOptions('', '')).toEqual({});
    expect(historyOptions(2083, 7)).toEqual({ bsYear: 2083, bsMonth: 7 });
    expect(historyOptions('2083', '13')).toEqual({ bsYear: 2083 });
    expect(historyOptions(1999, 'x')).toEqual({});
  });

  it('selects the rows a stat shows', () => {
    const rows = [
      { line: 2, errors: [] },
      { line: 3, errors: ['no employee'] },
    ];
    expect(historyRows(rows, '')).toHaveLength(2);
    expect(historyRows(rows, 'ok').map((r) => r.line)).toEqual([2]);
    expect(historyRows(rows, 'bad').map((r) => r.line)).toEqual([3]);
  });
});
