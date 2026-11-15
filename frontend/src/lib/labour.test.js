import { describe, expect, it } from 'vitest';
import { retirementNote } from './labour';

describe('retirement age against the Labour Act', () => {
  it('says nothing at the statutory age or when the rule is not in force', () => {
    expect(retirementNote(58, 58)).toBeNull();
    expect(retirementNote(55, null)).toBeNull();
  });

  it('names what a lower or higher age needs', () => {
    expect(retirementNote(55, 58)).toMatch(/^Below the 58 years .*Labour Council\.$/);
    expect(retirementNote(60, 58)).toMatch(/^Above the 58 years .*professional advice\.$/);
  });
});
