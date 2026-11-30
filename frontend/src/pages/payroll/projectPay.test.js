import { describe, expect, it } from 'vitest';
import { allocationBody, allocationProblem, linesText, shareTotal, ym } from './projectPay';

describe('project pay allocation', () => {
  it('checks shares', () => {
    expect(
      allocationProblem([
        { projectId: 'a', share: 60 },
        { projectId: 'b', share: 40 },
      ]),
    ).toBeNull();
    expect(
      allocationProblem([
        { projectId: 'a', share: 60 },
        { projectId: 'b', share: 50 },
      ]),
    ).toMatch(/110%/);
    expect(
      allocationProblem([
        { projectId: 'a', share: 60 },
        { projectId: 'a', share: 10 },
      ]),
    ).toMatch(/once/);
    expect(allocationProblem([{ projectId: 'a', share: 0 }])).toMatch(/above 0/);
    expect(allocationProblem([])).toBeNull();
    expect(shareTotal([{ share: '33.33' }, { share: '33.33' }, { share: '33.34' }])).toBe(100);
  });

  it('builds the body and the words', () => {
    expect(
      allocationBody('e1', { year: 2083, month: 4 }, [
        { projectId: 'a', share: 60 },
        { projectId: null, share: '' },
      ]),
    ).toEqual({
      employeeId: 'e1',
      bsYear: 2083,
      bsMonth: 4,
      lines: [{ projectId: 'a', share: '60' }],
    });
    expect(ym({ year: 2083, month: 4 })).toBe('2083-04');
    expect(
      linesText([
        { code: 'P1', share: '60.00' },
        { code: 'P2', share: '40.00' },
      ]),
    ).toBe('P1 60%, P2 40%');
    expect(linesText([])).toBe('Unallocated');
  });
});
