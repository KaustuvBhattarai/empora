import { describe, expect, it } from 'vitest';
import { columnType, listText } from './ReportTable';

describe('report cells on screen', () => {
  it('reads attendance flags as words', () => {
    expect(listText('[]')).toBe('—');
    expect(listText('["late","early_out"]')).toBe('Late, Early out');
    expect(listText(['missing_out'])).toBe('Missing out');
    expect(listText('not json')).toBe('not json');
  });

  it('types status, flags and day type columns', () => {
    expect(columnType({ key: 'status' })).toBe('status');
    expect(columnType({ key: 'flags' })).toBe('list');
    expect(columnType({ key: 'day_type' })).toBe('code');
    expect(columnType({ key: 'status', type: 'number' })).toBe('number');
    expect(columnType({ key: 'name_en' })).toBeUndefined();
  });
});
