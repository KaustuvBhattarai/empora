import { describe, expect, it } from 'vitest';
import { onTravel } from './travel';

describe('onTravel', () => {
  it('is a Travel day, or a worked day on a trip', () => {
    expect(onTravel({ status: 'Travel', flags: [] })).toBe(true);
    expect(onTravel({ status: 'Present', flags: [{ kind: 'Travel', tripId: 't1' }] })).toBe(true);
  });
  it('is not any other day', () => {
    expect(onTravel({ status: 'Absent', flags: [{ kind: 'Late', minutes: 5 }] })).toBe(false);
    expect(onTravel({ status: 'Present' })).toBe(false);
    expect(onTravel(undefined)).toBe(false);
  });
});
