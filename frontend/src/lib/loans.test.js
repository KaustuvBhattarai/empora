import { describe, expect, it } from 'vitest';
import { deductedOf, loanBody, loanState, monthWiseTotal, scheduleState } from './loans';

const advance = { id: 's1', kind: 'advance' };
const loan = { id: 's2', kind: 'loan' };
const general = { id: 's3', kind: 'general_advance' };
const base = { employeeId: 'e1', amount: 60000, startYear: 2083, startMonth: 8, installments: 6 };

describe('loanBody', () => {
  it('an Advance is paid over a number of instalments from the chosen month', () => {
    expect(loanBody(base, advance)).toEqual({
      schemeId: 's1',
      employeeId: 'e1',
      principal: '60000.00',
      scheduleMode: 'fixed',
      startBsYear: 2083,
      startBsMonth: 8,
      installments: 6,
    });
  });

  it('a Loan Repayment needs both the repayments and the monthly amount, and keeps the loan account', () => {
    expect(loanBody(base, loan).error).toBe('Enter the monthly repayment amount.');
    const b = loanBody({ ...base, emi: 10500, accountRef: ' VL-22 ' }, loan);
    expect(b).toMatchObject({ installments: 6, emi: '10500.00', accountRef: 'VL-22', scheduleMode: 'fixed' });
  });

  it('a month-wise General Advance lists its months, which must add up to the amount', () => {
    const months = [
      { year: 2083, month: 8, amount: 20000 },
      { year: 2083, month: 10, amount: 40000 },
    ];
    expect(loanBody({ ...base, mode: 'month_wise', months }, general)).toMatchObject({
      scheduleMode: 'month_wise',
      schedule: [
        { bsYear: 2083, bsMonth: 8, amount: '20000.00' },
        { bsYear: 2083, bsMonth: 10, amount: '40000.00' },
      ],
    });
    expect(loanBody({ ...base, mode: 'month_wise', months: months.slice(0, 1) }, general).error).toBe(
      'The months add up to 20000.00, not 60000.00.',
    );
    expect(loanBody({ ...base, mode: 'month_wise', months: [months[0], months[0], months[1]] }, general).error).toBe(
      'A month is listed twice.',
    );
  });

  it('names what is missing', () => {
    expect(loanBody(base, null).error).toBe('Choose the type of loan or advance.');
    expect(loanBody({ ...base, amount: '' }, advance).error).toBe('Enter the amount.');
    expect(loanBody({ ...base, startYear: null }, advance).error).toBe('Choose the month repayment starts from.');
    expect(loanBody({ ...base, installments: 0 }, advance).error).toBe('Enter the number of instalments.');
  });
});

describe('states', () => {
  it('shows Rigo’s schedule states and the loan’s own', () => {
    expect(scheduleState('skip')).toEqual({ tone: 'warning', label: 'Skip' });
    expect(scheduleState('paid').label).toBe('Paid');
    expect(loanState({ status: 'closed', state: 'completed' }).label).toBe('Completed');
    expect(loanState({ status: 'closed', state: 'closed' }).label).toBe('Closed');
    expect(loanState({ status: 'paused' }).label).toBe('Paused');
  });

  it('adds what Rigo recovered to what Empora recovered', () => {
    expect(deductedOf({ opening_repaid: '15000.00', repaid: '5000' })).toBe('20000.00');
    expect(monthWiseTotal([{ amount: '1.10' }, { amount: 2 }, { amount: '' }])).toBe('3.10');
  });
});
