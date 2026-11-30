import { describe, expect, it } from 'vitest';
import { changeMessage, uploadProblems } from './reporting';

describe('changeMessage', () => {
  it('says whether the change is applied or waits for a second HR user', () => {
    expect(changeMessage({ pending: false, applied: 3 })).toBe('Manager changed for 3 people.');
    expect(changeMessage({ pending: true, people: 1, requestId: 'r' })).toBe(
      'Sent for a second HR approval: 1 person. Nothing changes until it is approved.',
    );
    expect(changeMessage(null)).toBe('');
  });
});

describe('uploadProblems', () => {
  it('lists the rows with a problem, then the problems of the whole file', () => {
    const body = {
      rows: [
        { row: 2, errors: [] },
        { row: 3, errors: ['unknown employee code', 'unknown manager code'] },
      ],
      problems: ['Sita Sharma would end up reporting to someone who reports to them'],
    };
    expect(uploadProblems(body)).toEqual([
      'Row 3: unknown employee code, unknown manager code',
      'Sita Sharma would end up reporting to someone who reports to them',
    ]);
    expect(uploadProblems(undefined)).toEqual([]);
  });
});
