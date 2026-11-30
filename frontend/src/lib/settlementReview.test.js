import { describe, expect, it } from 'vitest';
import { decision, leaveDaysError, loanSplit, moneyText, reviewStatus, runStatus } from './settlementReview';

describe('settlement review', () => {
  it('names where the run is, and asks for a new calculation after a change', () => {
    expect(runStatus({ run: null })).toEqual({ tone: 'neutral', label: 'No run yet' });
    expect(runStatus({ run: { status: 'computed', locked: false }, stale: true }).label).toBe('Calculate again');
    expect(runStatus({ run: { status: 'approved', locked: false } }).label).toBe('Approved');
    expect(runStatus({ run: { status: 'locked', locked: true } })).toEqual({ tone: 'success', label: 'Paid' });
    expect(reviewStatus({ required: false }).label).toBe('Not needed');
    expect(reviewStatus({ required: true, status: 'paid' }).label).toBe('Paid');
  });

  it('splits a loan between payroll and outside recovery', () => {
    const loan = { outstanding: '10000.00' };
    expect(loanSplit(loan, '6000', '4000')).toEqual({ left: 0, error: null });
    expect(loanSplit(loan, '6000', '')).toEqual({ left: 4000, error: null });
    expect(loanSplit(loan, '9000', '4000').error).toMatch(/outstanding/);
  });

  it('checks leave days against the balance', () => {
    expect(leaveDaysError({ balance: '12' }, '8')).toBeNull();
    expect(leaveDaysError({ balance: '12' }, '13')).toMatch(/balance/);
    expect(leaveDaysError({ balance: '12' }, '-1')).toMatch(/negative/);
    expect(leaveDaysError({ balance: '12' }, '')).toBeNull();
  });

  it('builds the decision bodies', () => {
    expect(moneyText('1500')).toBe('1500.00');
    expect(moneyText('')).toBeNull();
    expect(decision('leave', { leaveTypeId: 't' }, { days: 8, note: ' cut ' })).toEqual({
      leave: [{ leaveTypeId: 't', days: '8', note: 'cut' }],
    });
    expect(decision('leave', { leaveTypeId: 't' }, { days: '' })).toEqual({ leave: [{ leaveTypeId: 't', days: null, note: null }] });
    expect(decision('loan', { loanId: 'l' }, { payroll: '6000', outside: '4000', note: '' }).loans[0]).toEqual({
      loanId: 'l',
      payroll: '6000.00',
      outside: '4000.00',
      receivedOn: null,
      note: null,
    });
    expect(decision('head', { code: 'BASIC' }, { amount: '24000', note: 'n' })).toEqual({
      heads: [{ code: 'BASIC', amount: '24000.00', note: 'n' }],
    });
  });
});
