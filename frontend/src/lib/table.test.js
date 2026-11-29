import { describe, expect, it } from 'vitest';
import { compareValues, csvCell, csvText, pageCount, pageOf, rangeLabel, sortRows } from './table';

describe('table sorting (UX-008)', () => {
  const rows = [
    { code: 'E10', name: 'sita', joined: '2024-01-01' },
    { code: 'E2', name: 'Ram', joined: null },
    { code: 'E1', name: 'peer', joined: '2025-03-01' },
    { code: 'E3', name: 'Aasha', joined: '' },
  ];

  it('orders text like a dictionary, with numbers inside it in numeric order', () => {
    expect(sortRows(rows, (r) => r.code).map((r) => r.code)).toEqual(['E1', 'E2', 'E3', 'E10']);
    expect(sortRows(rows, (r) => r.name).map((r) => r.name)).toEqual(['Aasha', 'peer', 'Ram', 'sita']);
    expect(sortRows(rows, (r) => r.name, 'desc').map((r) => r.name)).toEqual(['sita', 'Ram', 'peer', 'Aasha']);
  });

  it('puts empty values last in both directions', () => {
    expect(sortRows(rows, (r) => r.joined).map((r) => r.code)).toEqual(['E10', 'E1', 'E2', 'E3']);
    expect(sortRows(rows, (r) => r.joined, 'desc').map((r) => r.code)).toEqual(['E1', 'E10', 'E2', 'E3']);
  });

  it('keeps the order of equal rows and leaves the input alone', () => {
    const same = [
      { k: 1, v: 'a' },
      { k: 2, v: 'a' },
      { k: 3, v: 'a' },
    ];
    expect(sortRows(same, (r) => r.v, 'desc').map((r) => r.k)).toEqual([1, 2, 3]);
    const before = rows.map((r) => r.code);
    sortRows(rows, (r) => r.code, 'desc');
    expect(rows.map((r) => r.code)).toEqual(before);
  });

  it('compares numbers by value', () => {
    expect(compareValues(9, 10)).toBeLessThan(0);
    expect(sortRows([{ n: 100 }, { n: 9 }, { n: -1 }], (r) => r.n).map((r) => r.n)).toEqual([-1, 9, 100]);
  });
});

describe('table paging', () => {
  const list = Array.from({ length: 120 }, (_, i) => i + 1);

  it('cuts one page and keeps a page past the end on the last one', () => {
    expect(pageCount(120, 50)).toBe(3);
    expect(pageCount(0, 50)).toBe(1);
    expect(pageOf(list, 1, 50)).toHaveLength(50);
    expect(pageOf(list, 3, 50)).toEqual(list.slice(100));
    expect(pageOf(list, 9, 50)).toEqual(list.slice(100));
  });

  it('says which rows are showing', () => {
    expect(rangeLabel(1, 50, 6029)).toBe('1–50 of 6,029');
    expect(rangeLabel(121, 50, 6029)).toBe('6,001–6,029 of 6,029');
    expect(rangeLabel(1, 50, 0)).toBe('No rows');
  });
});

describe('table CSV', () => {
  it('neutralises cells a spreadsheet would run as a formula', () => {
    expect(csvCell('=SUM(A1)')).toBe("'=SUM(A1)");
    expect(csvCell('  @cmd')).toBe("'  @cmd");
    expect(csvCell('＝1+1')).toBe("'＝1+1");
    expect(csvCell('\tx')).toBe("'\tx");
    expect(csvCell('-12.5')).toBe('-12.5');
    expect(csvCell(-3)).toBe('-3');
  });

  it('quotes commas, quotes and line breaks, and writes yes or no', () => {
    expect(csvCell('Sharma, Sita')).toBe('"Sharma, Sita"');
    expect(csvCell('say "hi"')).toBe('"say ""hi"""');
    expect(csvCell(true)).toBe('Yes');
    expect(csvCell(null)).toBe('');
  });

  it('starts with a byte order mark and ends lines with CRLF', () => {
    expect(csvText(['Code', 'Name'], [['E1', 'सीता']])).toBe('﻿Code,Name\r\nE1,सीता\r\n');
  });
});
