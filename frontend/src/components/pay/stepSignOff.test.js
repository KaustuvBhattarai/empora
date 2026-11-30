import { describe, expect, it } from 'vitest';
import { signOffText, stepsMissing } from './stepSignOff';

describe('step sign-off helpers', () => {
  it('names who signed off', () => {
    const t = signOffText({ by: 'u', byName: 'Asha', at: '2026-09-17T04:45:00.000Z' });
    expect(t.startsWith('Reviewed by Asha, ')).toBe(true);
    expect(t.endsWith('10:30')).toBe(true);
    expect(signOffText(null)).toBe('');
  });

  it('lists the steps still to sign off only when required', () => {
    expect(stepsMissing({ required: false, steps: {} })).toEqual([]);
    expect(stepsMissing({ required: true, steps: { preflight: { by: 'u' }, inputs: null, review: null } })).toEqual([
      'Inputs',
      'Calculate & review',
    ]);
  });
});
