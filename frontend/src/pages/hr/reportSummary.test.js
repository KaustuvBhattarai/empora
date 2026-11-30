import { describe, expect, it } from 'vitest';
import { summaryChart, summaryText, withSummary } from './reportSummary';

const result = {
  columns: [
    { key: 'branch', header: 'Branch', type: 'text' },
    { key: 'job_level', header: 'Level', type: 'text' },
    { key: 'p0', header: 'Female', type: 'number' },
    { key: 'p1', header: 'Male', type: 'number' },
    { key: 'total', header: 'Total', type: 'number' },
  ],
  rows: [
    { branch: 'Branch A', job_level: 'L5', p0: 1, p1: 1, total: 2, rowKind: 'group' },
    { branch: 'Branch A', job_level: 'L6', p0: 1, p1: 0, total: 1, rowKind: 'group' },
    { branch: 'Branch A', job_level: 'Total', p0: 2, p1: 1, total: 3, rowKind: 'subtotal' },
    { branch: 'Branch B', job_level: 'L6', p0: 0, p1: 1, total: 1, rowKind: 'group' },
    { branch: 'Branch B', job_level: 'Total', p0: 0, p1: 1, total: 1, rowKind: 'subtotal' },
    { branch: 'Total', job_level: '', p0: 2, p1: 2, total: 4, rowKind: 'total' },
  ],
  summary: { rows: ['Branch', 'Level'], pivot: 'Gender', measure: 'Count' },
};

describe('builder summaries', () => {
  it('charts the subtotals of the first level, stacked by the pivot, with the same numbers as the table', () => {
    const c = summaryChart(result);
    expect(c.kind).toBe('columns');
    expect(c.labels).toEqual(['Branch A', 'Branch B']);
    expect(c.series).toEqual([
      { key: 'p0', label: 'Female', values: [2, 0] },
      { key: 'p1', label: 'Male', values: [1, 1] },
    ]);
    expect(c.table).toEqual({
      columns: ['Branch', 'Female', 'Male', 'Total'],
      rows: [
        ['Branch A', 2, 1, 3],
        ['Branch B', 0, 1, 1],
      ],
    });
  });

  it('draws bars of the totals without a pivot', () => {
    const one = {
      columns: [
        { key: 'branch', header: 'Branch' },
        { key: 'total', header: 'Count' },
      ],
      rows: [
        { branch: 'Branch A', total: 3, rowKind: 'group' },
        { branch: 'Total', total: 3, rowKind: 'total' },
      ],
      summary: { rows: ['Branch'], pivot: null, measure: 'Count' },
    };
    const c = summaryChart(one);
    expect(c.kind).toBe('bars');
    expect(c.bars).toEqual([{ label: 'Branch A', value: 3 }]);
    expect(c.table.columns).toEqual(['Branch', 'Count']);
    expect(summaryText(one, 'people')).toBe('Count of people by Branch');
    expect(summaryText(result, 'people')).toBe('Count of people by Branch, then by Level, split by Gender');
  });

  it('keeps the summary consistent as it is edited', () => {
    const def = { dataset: 'employees', columns: ['emp_code'] };
    expect(withSummary(def, { rows: ['branch'] }).summary).toEqual({ rows: ['branch'], pivot: null, measure: 'count', of: null });
    const two = withSummary(withSummary(def, { rows: ['branch', 'job_level'] }), { pivot: 'gender' });
    expect(two.summary.pivot).toBe('gender');
    // The pivot cannot be a column already counted by; no first column, no summary.
    expect(withSummary(two, { pivot: 'branch' }).summary.pivot).toBeNull();
    expect(withSummary(two, { rows: [null, 'job_level'] }).summary).toBeNull();
    expect(withSummary(two, { measure: 'avg', of: 'service_years' }).summary).toMatchObject({ measure: 'avg', of: 'service_years' });
  });
});
