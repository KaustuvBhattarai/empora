import { describe, expect, it } from 'vitest';
import { niceScale } from './palette';

describe('axis scale', () => {
  it('gives whole-number ticks for counts', () => {
    expect(niceScale(1, { integer: true }).ticks).toEqual([0, 1]);
    expect(niceScale(3, { integer: true }).ticks).toEqual([0, 1, 2, 3]);
    expect(niceScale(10, { integer: true }).ticks.every(Number.isInteger)).toBe(true);
    expect(niceScale(18, { integer: true }).ticks.every(Number.isInteger)).toBe(true);
  });

  it('keeps fine steps for measures', () => {
    expect(niceScale(1).ticks).toEqual([0, 0.25, 0.5, 0.75, 1]);
    expect(niceScale(0)).toEqual({ top: 1, ticks: [0, 1] });
  });
});
