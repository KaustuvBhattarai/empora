import { describe, expect, it } from 'vitest';
import { daysIn, eligibilityText, paysText, requestValid, typeBody, typeForm, typeValid, unitsText } from './allowanceTypes';

const TYPE = {
  id: 't1',
  name: 'Site Allowance',
  code: 'SITE',
  componentCode: 'SITE_ALW',
  unit: 'day',
  calc: 'amount',
  amount: 500,
  rate: null,
  maxUnits: 10,
  eligibleLevels: ['Worker'],
  eligibleDesignationIds: ['p1'],
  eligibleCategoryIds: [],
};

describe('allowance types', () => {
  it('says what a type pays and who may ask', () => {
    expect(paysText(TYPE)).toMatch(/500.* a day$/);
    expect(paysText({ ...TYPE, calc: 'rate', rate: 0.5, unit: 'count' })).toBe('0.5 of the day’s wage a unit');
    expect(eligibilityText(TYPE, [{ id: 'p1', name: 'Fitter' }])).toBe('Worker, Fitter');
    expect(eligibilityText({ ...TYPE, eligibleLevels: [], eligibleDesignationIds: [] })).toBe('Everyone');
    expect(unitsText(3, 'day')).toBe('3 days');
    expect(unitsText(1, 'count')).toBe('1 unit');
  });
  it('round-trips the form and sends only the chosen calculation', () => {
    const f = typeForm(TYPE);
    expect(typeValid(f)).toBe(true);
    expect(typeBody(f)).toMatchObject({ code: 'SITE', amount: 500, rate: null, maxUnits: 10 });
    const rate = { ...f, calc: 'rate', rate: '' };
    expect(typeValid(rate)).toBe(false);
    expect(typeBody({ ...rate, rate: '0.25', code: '' })).toMatchObject({ amount: null, rate: 0.25 });
    expect(typeBody({ ...rate, rate: '0.25', code: '' })).not.toHaveProperty('code');
    expect(typeValid({ ...typeForm(null), name: 'X' })).toBe(false);
  });
  it('checks a request against the dates and the most units', () => {
    const r = { fromDate: '2026-08-18', toDate: '2026-08-20', units: 3, reason: 'site visit' };
    expect(daysIn(r.fromDate, r.toDate)).toBe(3);
    expect(requestValid(r, TYPE)).toBe(true);
    expect(requestValid({ ...r, units: 4 }, TYPE)).toBe(false);
    expect(requestValid({ ...r, units: 11 }, { ...TYPE, unit: 'count' })).toBe(false);
    expect(requestValid({ ...r, reason: ' ' }, TYPE)).toBe(false);
    expect(requestValid(r, null)).toBe(false);
  });
});
