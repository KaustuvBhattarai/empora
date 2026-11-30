import { describe, expect, it } from 'vitest';
import { ruleBody, ruleProblem, ruleSummary } from './childEducation';

describe('children education allowance rule', () => {
  it('says what the rule pays', () => {
    expect(ruleSummary({ enabled: false })).toBe('Off: nothing is paid.');
    expect(ruleSummary({ enabled: true, amountPerChild: '1500', maxChildren: 2, maxAge: 18, needsFeeEntry: true })).toBe(
      'On: NPR 1,500.00 a month for each child under 18 with an approved education fee entry, up to 2 children.',
    );
  });

  it('needs an amount to switch on', () => {
    expect(ruleProblem({ enabled: true, amountPerChild: '0', maxChildren: 2 })).toMatch(/amount/);
    expect(ruleProblem({ enabled: false, amountPerChild: '0', maxChildren: 2 })).toBeNull();
    expect(ruleBody({ enabled: true, amountPerChild: 1500, maxChildren: '2', maxAge: '', needsFeeEntry: true })).toEqual({
      enabled: true,
      amountPerChild: '1500',
      maxChildren: 2,
      maxAge: null,
      needsFeeEntry: true,
    });
  });
});
